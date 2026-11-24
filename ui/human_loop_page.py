"""Page 3 - Human in the Loop: where people decide, how it is enforced, and the live queues."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import diagrams


def render(ctx: dict) -> None:
    r, store = ctx["r"], ctx["store"]
    st.title("Human in the Loop")
    st.caption("The engine proposes; people decide. AI can suggest wording, but it cannot approve, contact or change a rule outcome.")

    approvals = pd.DataFrame(store.table("approvals"))
    decided = set(approvals["opportunity_id"]) if not approvals.empty else set()
    leads = [d for d in r.leads]
    pending = [d for d in leads if d.opportunity_id not in decided]
    review = [d for d in r.decisions if d.outcome in ("REVIEW", "WARRANTY_REVIEW")]
    rejected = int((approvals["decision"] == "REJECTED").sum()) if not approvals.empty else 0
    approved = int((approvals["decision"] == "APPROVED").sum()) if not approvals.empty else 0

    k = st.columns(4)
    k[0].metric("Leads awaiting approval", len(pending))
    k[1].metric("Approved", approved)
    k[2].metric("Rejected", rejected)
    k[3].metric("Review tasks open", len(review))

    st.subheader("Where the human is in the flow")
    st.graphviz_chart(diagrams.hitl())

    st.subheader("The five human checkpoints")
    st.table(pd.DataFrame([
        ("1. Review task", "BR01, BR02, BR13, BR14", "Machine or evidence is uncertain: ownership, dealer mismatch, warranty vs customer-pay, non-budget decline",
         "Dealer admin / service manager", "Resolve the doubt. Engine re-runs; may then become a lead"),
        ("2. Approval gate", "BR03, BR15", "Every LEAD, before any customer contact. Account Manager Only customers need the account manager",
         "Service sales lead (+ account manager)", "Approve, or Reject with a mandatory reason"),
        ("3. Edit and send", "Guards on the draft", "GPT-4o draft is never sent automatically",
         "Service sales lead", "Edit the draft, then contact through the permitted channel"),
        ("4. Record outcome", "Learning loop", "After follow-up the result is stored against the original signal IDs",
         "Service sales lead", "WON / LOST / DEFERRED with value"),
        ("5. Governance", "config.yaml", "Rejections and outcomes show where scoring or rules are wrong",
         "Aftersales manager", "Tune weights, windows and bands; re-run tests"),
    ], columns=["Checkpoint", "Rule / control", "When it triggers", "Who", "Human action"]))

    st.subheader("How the approval pause works (LangGraph)")
    st.graphviz_chart(diagrams.approval_sequence())
    st.markdown(
        "`interrupt()` stops the graph and saves its state under a thread ID. Nothing downstream (recording, contact) "
        "can run until the approver resumes it with `Command(resume=...)`. The same rules are also enforced in the "
        "data layer: `store.approve` accepts only open leads, requires a reason to reject, enforces BR03, and "
        "`record_outcome` accepts only approved leads - all inside one transaction, so a second writer cannot slip "
        "between the check and the write. A person cannot skip the gate by calling a different screen or tool.")

    st.subheader("How to do it well")
    left, right = st.columns(2)
    with left:
        st.markdown(
            "**Principles**\n"
            "- **Gate the action, not the analysis.** Let the engine score everything; require a person only before outreach and when uncertain.\n"
            "- **Enforce in code, not in a prompt.** Rules live in the store and tools, so no UI or AI path can bypass them.\n"
            "- **Show the evidence next to the button.** Approver sees the explanation, record IDs, suppressions checked and score breakdown.\n"
            "- **Make rejection useful.** Reason is mandatory and feeds scoring review.\n"
            "- **Log everything.** Who, role, when, why, offer and signal IDs.\n"
            "- **Do not over-ask.** Only LEAD and uncertain cases reach a human; suppressed and no-lead machines do not.")
    with right:
        st.markdown(
            "**Already enforced in code**\n"
            "- **BR03 lives inside `store.approve`**, not in a screen. The dashboard, the MCP tool server, the "
            "LangGraph workflow and the voice agent all reach the same gate, in the same transaction as the write.\n"
            "- **Identity is never an argument.** The tool server takes it from the process it was launched as; the "
            "workflow takes it from a principal fixed when the graph is built, not from the resume payload.\n"
            "- **Approvals and outcomes are append-only.** Changing your mind adds a row; nothing is overwritten.\n"
            "- **The checkpointer is injectable**, so a deployment can keep a paused approval across a restart.\n\n"
            "**Still missing for production**\n"
            "- Real sign-in. Behind Streamlit authentication the identity is real; with none configured the app runs "
            "as an openly-marked demo identity, and `storage.require_authenticated` is what refuses writes from it.\n"
            "- A **review-task queue with resolution actions**: REVIEW cases are listed, but resolving one is still "
            "a manual step outside the app.\n"
            "- Notifications and an SLA: remind if a lead is unapproved for N days, escalate, expire stale leads.\n"
            "- An approval audit report for the aftersales manager.")

    st.subheader("Live queues")
    q1, q2 = st.tabs(["Leads awaiting approval", "Review tasks (human must resolve)"])
    with q1:
        if pending:
            st.dataframe(pd.DataFrame([{
                "opportunity": d.opportunity_id, "dealer": f"{d.dealer_id} {d.dealer_name}", "customer": d.customer_name,
                "band": d.band, "score": d.score, "urgent": d.urgent,
                "approver needed": " + ".join(d.approvals_required)} for d in pending]), hide_index=True)
            st.caption("Open the Lead Engine page, tab 'Lead detail and approval', to approve or reject.")
        else:
            st.success("No leads are waiting for approval.")
    with q2:
        if review:
            st.dataframe(pd.DataFrame([{
                "asset": d.asset_id, "type": d.outcome, "dealer": f"{d.dealer_id} {d.dealer_name}", "customer": d.customer_name,
                "why a person is needed": d.reason,
                "rules": ", ".join(sorted({x.rule_id for x in d.rule_results if x.result in ("REVIEW", "SUPPRESS")}))}
                for d in review]), hide_index=True)
        else:
            st.success("No review tasks.")
