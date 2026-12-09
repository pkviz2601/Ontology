"""Page 3 - Human in the Loop: where people decide, how it is enforced, and the live queues."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import diagrams, story_content


def render(ctx: dict) -> None:
    r, store = ctx["r"], ctx["store"]
    st.subheader("Human in the Loop")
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

    st.subheader("Why the person matters more than the rules or the agents")
    st.markdown("Rules and agents make the engine fast and consistent. They do not make it accountable. "
                "Each layer has a job, a limit, and a point where a person has to step in.")
    st.table(pd.DataFrame(story_content.WHY_HUMAN, columns=["Layer", "Good at", "Cannot do", "What the person adds"]))
    st.markdown("\n".join(f"- {p}" for p in story_content.WHY_POINTS))
    st.markdown("**Enforced in code, not by good behaviour**")
    st.markdown("\n".join(f"- {p}" for p in story_content.ENFORCED))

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
