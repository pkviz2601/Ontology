"""About Project > Roles and workflows: who does what in DealerPulse (sales rep, account manager, service manager, data owner,
aftersales manager), with live numbers. The sales-rep view has the lead-reading walkthrough."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import story_content
from .diagrams import AMBER, BLUE, GREEN, GREY, RED, _BASE

FLOW = "digraph G {" + _BASE % "LR" + f'''
  node [fontsize=11];
  q  [label="1 Open the\\nLead queue", fillcolor="{BLUE}"];
  p  [label="2 Pick a lead\\nurgent first, then\\nhighest score", fillcolor="{BLUE}"];
  rd [label="3 Read the card\\nissue · action · priority", fillcolor="{BLUE}"];
  ck [label="4 Check the proof\\nevidence · rules ·\\nexplanation", fillcolor="{BLUE}"];
  dc [label="5 DECIDE", fillcolor="{AMBER}", shape=hexagon];
  ap [label="Approve", fillcolor="{GREEN}"];
  rj [label="Reject\\n(reason required)", fillcolor="{RED}"];
  ct [label="6 Contact the customer\\nedit the AI draft, use the\\npermitted channel", fillcolor="{GREEN}"];
  oc [label="7 Record the outcome\\nWON · LOST · DEFERRED", fillcolor="{GREEN}"];
  lg [label="Logged: who, when, why\\nfeeds scoring review", fillcolor="{GREY}"];
  q -> p -> rd -> ck -> dc;
  dc -> ap; dc -> rj;
  ap -> ct -> oc -> lg;
  rj -> lg;
}}'''

CHOICES = [
    ("Approve", "The evidence is convincing and the recommended action makes sense.",
     "The lead is cleared for outreach. The outcome section unlocks. Nothing is sent automatically.",
     "Service sales lead. For Account Manager Only customers, only the account manager (BR03)."),
    ("Reject", "The evidence is weak, the customer is already being served, or the timing is wrong.",
     "The lead is closed. A reason is mandatory; it is kept in the audit trail and used to review scoring.",
     "Service sales lead or account manager."),
    ("Write the customer message", "After approving, when you want a first message.",
     "AI assistance tab: GPT-4o drafts a short message with no prices or promises. You edit it and send it yourself. "
     "Not available for Do Not Contact customers.", "Service sales lead."),
    ("Record the outcome", "After you have followed up with the customer.",
     "Pick WON, LOST or DEFERRED and enter the value. It is stored against the original evidence IDs so the engine can learn.",
     "Only after approval."),
    ("Ask the copilot", "You have a question: which leads are urgent, what is open on this machine, why was it suppressed.",
     "Answers from the engine's data with record IDs. It can read only; it cannot approve, reject or contact anyone.",
     "Anyone."),
    ("Do nothing yet", "You are unsure or waiting for information.",
     "The lead stays Awaiting decision. It is not lost and no customer is contacted.", "Anyone."),
]


def _critical_alerts(r) -> list[dict]:
    """Critical, still-active alerts and what became of each machine (live).

    One of the four urgency triggers, not the definition of urgency - see `_urgent`.
    """
    from .machines_view import LABEL
    tel = r.ds.telematics
    crit = tel[(tel["severity_rank"] >= 4) & (tel["event_status"].astype(str).str.lower() == "active")]
    rows = []
    for _, e in crit.iterrows():
        res = r.results.get(e["asset_id"])
        ds_ = [d for d in (res.decisions if res else []) if d.subsystem == e["subsystem"]]
        rows.append({"Alert": e["event_id"], "Machine": e["asset_id"], "Subsystem": e["subsystem"],
                     "Machine outcome": LABEL.get(res.outcome, (res.outcome,))[0] if res else "",
                     "Urgent lead?": "Yes" if any(d.urgent and d.outcome == "LEAD" for d in ds_) else "No",
                     "Why": (ds_[0].reason if ds_ else (res.decisions[0].reason if res and res.decisions else ""))})
    return rows


def _urgent(ctx: dict, audience: str) -> None:
    """What URGENT means and what each role should do about it."""
    r = ctx["r"]
    urgent = [d for d in r.leads if d.urgent]
    st.markdown("#### Urgent leads")
    st.markdown("**What it is:** a lead is **URGENT** when any one of four things is true: a **Critical alert "
                "that is still Active**, an **inspection that says to act before further use or immediately**, "
                "**service overdue by operating hours**, or a **contract inside its renewal window**. "
                "Urgent leads sit at the top of the Lead queue, above higher-scoring ones, with a red URGENT badge.")
    k = st.columns(3)
    k[0].metric("Urgent leads now", len(urgent))
    k[1].metric("Critical active alerts", len(_critical_alerts(r)),
                help="One of the four triggers. Most urgent leads in this data are urgent for one of the other three.")
    k[2].metric("Score 'urgency' points", f"{r.cfg.scoring['urgency']} max",
                help="A separate part of the score for time-sensitive leads. It never sets the URGENT flag.")
    if audience == "rep":
        st.markdown("**What you do:** open urgent leads first, check the evidence as usual, and decide the same day. "
                    "Approving an urgent lead is the same step as any other; it simply should not wait in the queue.")
    else:
        st.markdown("**What you do:** a Critical alert on a machine that is in review is not a sales lead, so it never shows as urgent. "
                    "It is still a safety or breakdown risk. Settle these review tasks first.")
    rows = _critical_alerts(r)
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={"Why": st.column_config.TextColumn(width="large")})
        st.caption("A Critical alert makes a lead urgent only if the machine first passes ownership, consent, warranty and open-repair checks. "
                   "Otherwise it goes to review and no urgent lead exists - which is why the two numbers above do not match, "
                   "and why a lead can be urgent with no Critical alert at all.")
    else:
        st.info("No Critical active alerts in the data.")


def _sales_rep(ctx: dict) -> None:
    r, store = ctx["r"], ctx["store"]
    cfg = r.cfg
    st.markdown("**Your job in one line:** the engine finds and explains the opportunities. You decide which ones to act on, "
                "and you are the only one who contacts a customer.")

    leads = list(r.leads)
    decided = {a["opportunity_id"]: a["decision"] for a in store.table("approvals")}
    pending = [d for d in leads if d.opportunity_id not in decided]
    k = st.columns(4)
    k[0].metric("Leads in the queue", len(leads))
    k[1].metric("Urgent", sum(1 for d in leads if d.urgent), help="A critical, active machine alert. Pinned to the top.")
    k[2].metric("Awaiting your decision", len(pending))
    k[3].metric("Review tasks (not for you to sell)", sum(1 for d in r.decisions if d.outcome in ("REVIEW", "WARRANTY_REVIEW")),
                help="Uncertain cases go to a dealer admin or service manager, not to the sales rep.")

    # ------------------------------------------------------------ the day
    st.markdown("#### Your working flow")
    st.graphviz_chart(FLOW)
    st.caption("Steps 1 to 4 are reading. Step 5 is the only point where you commit. Everything before it is free and reversible.")

    # ------------------------------------------------------------ the card
    st.markdown("#### How to read a lead card")
    ex = next((d for d in leads if d.urgent), leads[0] if leads else None)
    a, b, c = st.columns(3)
    with a:
        with st.container(border=True):
            st.markdown("##### :red[1 · The issue]")
            st.markdown("**What happened on the machine.** The evidence is grouped by type: alert, repair, inspection, quote. "
                        "Each line shows the latest record and its date.")
            st.caption("Ask yourself: is this a real problem the customer would care about?")
    with b:
        with st.container(border=True):
            st.markdown("##### :green[2 · Recommended action]")
            st.markdown("**What to offer.** The offer, who to contact, by which channel, who must approve, and any warning "
                        "(for example: do not promise warranty cover).")
            st.caption("Ask yourself: do I know what I would say on the call?")
    with c:
        with st.container(border=True):
            st.markdown("##### 3 · Priority")
            st.markdown(f"**How soon to act.** A score out of 100: **High** from {cfg.scoring['bands']['High']}, "
                        f"**Medium** from {cfg.scoring['bands']['Medium']}. It is built from severity, corroboration, value, "
                        "urgency and recency.")
            st.caption("Ask yourself: does this go before my other leads?")

    if ex:
        offer = r.ds.offers.set_index("offer_id").to_dict("index").get(ex.offer_id, {})
        with st.container(border=True):
            st.markdown(f"**Live example: {ex.asset_id} · {ex.customer_name} · {ex.subsystem}**" + ("  :red-badge[URGENT]" if ex.urgent else ""))
            e = st.columns(4)
            e[0].metric("Score", f"{ex.score}/100", ex.band, delta_color="off")
            e[1].metric("Recommended", f"{ex.offer_id}", offer.get("offer_name", ""), delta_color="off")
            e[2].metric("Evidence records", len(ex.signal_ids))
            e[3].metric("Approval", " + ".join(ex.approvals_required))
            st.markdown(f"**Why it is a lead:** {ex.reason}")
            if offer.get("important_limitation"):
                st.warning(f"Tell the customer: {offer['important_limitation']}", icon="⚠️")

    # ------------------------------------------------------------ proof
    st.markdown("#### Before you decide: three places to check the proof")
    p = st.columns(3)
    for col, (title, text) in zip(p, [
        ("Evidence timeline", "Every source record with its ID and date, in order. This is the facts."),
        ("Rules checked", "Each business rule with Pass, Info, Suppress, Review or Defer. This shows nothing was skipped: consent, "
                          "ownership, open repair, live quote, warranty."),
        ("Explanation (BR15)", "One readable page: the evidence, why it belongs together, the rules, and who must approve. "
                               "Use the GPT-4o rewrite for easier wording, and the judge button to check it.")]):
        with col, st.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)

    _urgent(ctx, "rep")

    # ------------------------------------------------------------ choices
    st.markdown("#### What you can decide")
    st.dataframe(pd.DataFrame(CHOICES, columns=["Choice", "Use it when", "What happens", "Who can"]), hide_index=True,
                 width="stretch", column_config={x: st.column_config.TextColumn(width="large") for x in ("Use it when", "What happens")})

    # ------------------------------------------------------------ what you will not do
    left, right = st.columns(2)
    with left:
        st.markdown("#### Rules of thumb")
        st.markdown("- **Urgent first.** Red URGENT leads are a critical, active alert.\n"
                    "- **Read the warning.** The yellow box says what you must not promise.\n"
                    "- **Lock icon = account manager.** If the customer is Account Manager Only, you cannot approve.\n"
                    "- **Rejecting is useful.** A good reason helps the dealer tune the scoring.\n"
                    "- **No approval, no contact.** The system will not let you record an outcome on an unapproved lead.")
    with right:
        st.markdown("#### What is not your job")
        st.markdown("- **Fixing uncertain machines.** REVIEW and WARRANTY_REVIEW go to a service manager or admin.\n"
                    "- **Chasing customers already served.** An open repair or a live quote is shown as handled, not as a lead.\n"
                    "- **Doing the maths.** Rules, scores and routing are fixed code. GPT-4o only writes wording and answers questions.\n"
                    "- **Contacting Do Not Contact customers.** They never become a lead.")

    st.info("Where to do this in the app: **Lead Engine → Lead queue** to see the list, **Lead detail and approval** to read and decide, "
            "**All machines** to see every machine and why it is or is not a lead.", icon=":material/arrow_forward:")


# ====================================================================== other roles
ROLES = [
    # role, in one line, what they do, where in the app, built into the app?
    ("Service sales rep", "Decides which leads to act on and contacts the customer",
     "Reads the lead queue and lead detail, approves or rejects, edits the AI draft, records the outcome",
     "Lead Engine: Lead queue, Lead detail and approval", "Yes: role in the sidebar (Service Sales Lead)"),
    ("Account manager", "Approves leads for Account Manager Only customers (BR03)",
     "Uses the same lead screen; only this role can approve those leads", "Lead Engine: Lead detail and approval",
     "Yes: role in the sidebar (Account Manager)"),
    ("Service manager / dealer admin", "Resolves uncertain machines (REVIEW, WARRANTY_REVIEW)",
     "Reads the review task and its reason; fixes ownership, dealer, warranty or consent doubts in the source systems",
     "Human in the Loop: review tasks", "Design role. Resolving happens outside the app today"),
    ("Data owner", "Keeps the source extracts clean",
     "Reads data-quality findings with a suggested action; fixes the source, then the engine is re-run",
     "Lead Engine: Data quality; About: Data", "Design role"),
    ("Aftersales manager", "Watches results and tunes the engine",
     "Reviews approvals, rejections with reasons and outcomes; tunes weights and rules; checks AI usage and cost",
     "Approvals and outcomes; Evaluation and Cost; About: Business rules, Scoring", "Design role. Rules and weights are editable in the app"),
]


def _service_manager(ctx: dict) -> None:
    r = ctx["r"]
    st.markdown("**Your job in one line:** a machine lands with you when the engine is not sure. You settle the doubt; "
                "the engine never guesses on ownership, warranty or consent.")
    rev = [d for d in r.decisions if d.outcome in ("REVIEW", "WARRANTY_REVIEW")]
    k = st.columns(3)
    k[0].metric("Review tasks now", len(rev))
    k[1].metric("Warranty reviews (BR13)", sum(1 for d in rev if d.outcome == "WARRANTY_REVIEW"),
                help="A condition inside active base warranty goes to the warranty team, not to sales.")
    k[2].metric("Other reviews (BR01, BR02, BR14)", sum(1 for d in rev if d.outcome == "REVIEW"))
    st.markdown("#### What you do")
    st.markdown("1. Open **About Project > Human in the Loop** and read the list of review tasks. Each shows the machine, customer and reason.\n"
                "2. Decide what is wrong: ownership mismatch, wrong dealer, warranty versus customer-pay, unclear subsystem, consent.\n"
                "3. Fix it at the source (the dealer or customer record), then re-run the engine. The machine may then become a lead or be suppressed.")
    if rev:
        st.dataframe(pd.DataFrame([{"Machine": d.asset_id, "Customer": d.customer_name, "Dealer": f"{d.dealer_id} {d.dealer_name}",
                                    "Outcome": d.outcome,
                                    "Why it needs a person": d.reason or "; ".join(x.reason for x in d.rule_results if x.result not in ("PASS", "INFO"))}
                                   for d in rev]), hide_index=True, width="stretch",
                     column_config={"Why it needs a person": st.column_config.TextColumn(width="large")})
    _urgent(ctx, "manager")
    st.caption("Honest limit: the app lists these tasks but cannot yet close them. Resolution is a manual step outside the app.")


def _data_owner(ctx: dict) -> None:
    dq = pd.DataFrame(ctx["r"].ds.dq_log)
    st.markdown("**Your job in one line:** the engine is only as good as the extracts. Findings are logged, never silently fixed, "
                "so you can correct them where they start.")
    warn = int((dq["severity"] == "WARN").sum()) if len(dq) else 0
    k = st.columns(3)
    k[0].metric("Findings", len(dq))
    k[1].metric("Warnings", warn, "need attention", delta_color="off")
    k[2].metric("Info", len(dq) - warn, "handled by the engine", delta_color="off")
    st.markdown("#### What you do")
    st.markdown("1. Open **Lead Engine: Data quality**. Findings are grouped by type with a suggested action.\n"
                "2. Start with **warnings**: they can change a decision (for example a customer or dealer mismatch sends a machine to review).\n"
                "3. Correct the source extract and reload. **Info** items are already handled by a rule and need no action.")
    if len(dq):
        st.dataframe(dq.rename(columns={"severity": "Severity", "entity": "Entity", "record_id": "Record", "issue": "Issue"}),
                     hide_index=True, height=260, width="stretch", column_config={"Issue": st.column_config.TextColumn(width="large")})


def _manager(ctx: dict) -> None:
    r, store = ctx["r"], ctx["store"]
    st.markdown("**Your job in one line:** make sure the engine is finding the right leads, and that the cost of the AI help is acceptable.")
    ap = pd.DataFrame(store.table("approvals"))
    oc = pd.DataFrame(store.table("outcomes"))
    rejected = int((ap["decision"] == "REJECTED").sum()) if len(ap) else 0
    k = st.columns(4)
    k[0].metric("Approved", int((ap["decision"] == "APPROVED").sum()) if len(ap) else 0)
    k[1].metric("Rejected", rejected)
    k[2].metric("Outcomes recorded", len(oc))
    k[3].metric("Leads still waiting", len(r.leads) - len(ap))
    st.markdown("#### What you do")
    st.table(pd.DataFrame([
        ("Look at rejections and their reasons", "Lead Engine: Approvals and outcomes", "Many rejections for one reason means a rule or weight is off"),
        ("Look at won, lost and deferred", "Lead Engine: Approvals and outcomes", "Shows which kinds of lead actually convert"),
        ("Tune rules, thresholds and weights", "About: Business rules, Scoring", "Changes re-run every machine; the tests must still pass"),
        ("Check AI use and cost", "Evaluation and Cost", "Calls, tokens, estimated cost and the live accuracy tests"),
    ], columns=["Task", "Where", "Why"]))
    if rejected:
        st.markdown("**Rejection reasons so far**")
        st.dataframe(ap[ap["decision"] == "REJECTED"][["opportunity_id", "approver", "reason"]], hide_index=True, width="stretch")


def _account_manager(ctx: dict) -> None:
    r, store = ctx["r"], ctx["store"]
    am = [d for d in r.leads if "Account manager" in d.approvals_required]
    decided = {a["opportunity_id"] for a in store.table("approvals")}
    st.markdown("**Your job in one line:** some customers asked to be contacted only through their account manager. "
                "For those leads you are the approver (BR03).")
    k = st.columns(2)
    k[0].metric("Leads that need you", len(am))
    k[1].metric("Still waiting", sum(1 for d in am if d.opportunity_id not in decided))
    st.markdown("#### What you do")
    st.markdown("1. Set your role to **Account Manager** in the sidebar.\n"
                "2. Open **Lead detail and approval**. Leads with the lock warning are yours.\n"
                "3. Read the evidence and approve or reject, exactly like a sales rep. The sales rep cannot approve these leads.")
    if am:
        st.dataframe(pd.DataFrame([{"Lead": d.opportunity_id, "Machine": d.asset_id, "Customer": d.customer_name, "Score": d.score,
                                    "Status": "Decided" if d.opportunity_id in decided else "Waiting"} for d in am]),
                     hide_index=True, width="stretch")


def render(ctx: dict) -> None:
    st.subheader("The story of one lead")
    st.markdown("DealerPulse has one rule for everyone: **the engine proposes, a person decides**. This is how a lead moves from "
                "a messy extract to a recorded outcome, and who owns each step.")
    st.graphviz_chart(story_content.lead_flow_dot())
    st.dataframe(pd.DataFrame(story_content.LEAD_FLOW, columns=["Step", "Role", "What they do", "What they must not do", "Hands off to"]),
                 hide_index=True, width="stretch",
                 column_config={c: st.column_config.TextColumn(width="large") for c in ("What they do", "What they must not do", "Hands off to")})
    st.caption("Why the person matters more than the rules or the agents is on the **Human in the Loop** tab.")
    st.subheader("Who does what")
    st.markdown("Pick a role to see what that person reads, what they can decide, and where to do it. Numbers are live.")
    st.dataframe(pd.DataFrame(ROLES, columns=["Role", "In one line", "What they do", "Where in the app", "Built into the app?"]),
                 hide_index=True, width="stretch",
                 column_config={c: st.column_config.TextColumn(width="large") for c in ("In one line", "What they do", "Where in the app")})
    st.caption("Only the two sales roles are switchable in the sidebar today. The other roles describe who should own each task; "
               "the app shows them their data but does not restrict access by role yet.")
    views = {"Service sales rep": _sales_rep, "Account manager": _account_manager, "Service manager / dealer admin": _service_manager,
             "Data owner": _data_owner, "Aftersales manager": _manager}
    pick = st.pills("View as", list(views), default="Service sales rep", key="roles-pick")
    st.divider()
    views[pick or "Service sales rep"](ctx)
