"""Page 2 - Lead Engine: the working dealer dashboard (queue, detail + approval, copilot, machines, outcomes, DQ)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import copilot_view, dq_view, lead_detail, machines_view


def render(ctx: dict) -> None:
    r, store, llm = ctx["r"], ctx["store"], ctx["llm"]
    dealer_id, dealer_choice = ctx["dealer_id"], ctx["dealer_choice"]
    user, role = ctx["user"], ctx["role"]

    st.title("Lead Engine")
    leads = r.lead_table()
    machines = r.machine_table()
    if dealer_id:
        leads = leads[leads["dealer"].str.startswith(dealer_id)]
    offers = r.ds.offers.set_index("offer_id").to_dict("index")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Machines evaluated", len(machines))
    c2.metric("Leads", len(leads))
    c3.metric("Urgent", int(leads["urgent"].sum()) if len(leads) else 0,
              help="A lead is URGENT when its machine has a Critical alert that is still Active. Urgent leads are pinned to the top of the queue. "
                   "It is a count, not a button. To see one, use the sidebar: Fast lane demo, inject a Critical alert.")
    c4.metric("Data-quality findings", len(r.ds.dq_log))

    tab_q, tab_d, tab_c, tab_m, tab_o, tab_dq = st.tabs(
        ["Lead queue", "Lead detail and approval", "Ask the copilot", "All machines", "Approvals and outcomes",
         "Data quality"])

    # ------------------------------------------------------------------ queue
    with tab_q:
        st.caption("Urgent leads are pinned to the top; the rest are ranked by score. Rules, scores and routing are "
                   "deterministic; GPT-4o only writes text. No customer is contacted until a lead is approved.")
        from .machines_view import LABEL, MEANING
        q = leads.copy()
        out = {d.opportunity_id: d for d in r.leads}
        q.insert(2, "outcome", [LABEL[out[o].outcome][0] for o in q["opportunity_id"]])
        q.insert(3, "why", [out[o].reason for o in q["opportunity_id"]])
        q["urgent"] = ["🔴 URGENT" if u else "No" for u in q["urgent"]]  # text, not a checkbox that looks like a button
        st.dataframe(q[["rank", "asset_id", "outcome", "why", "customer", "subsystem", "offer", "secondary", "score",
                        "band", "urgent", "dealer", "approval"]], hide_index=True,
                     column_config={"why": st.column_config.TextColumn("Why it is a lead", width="large"),
                                    "outcome": st.column_config.TextColumn("Outcome", width="small")})
        with st.expander("How URGENT works, and why none are urgent right now"):
            st.markdown("**Rule (BR08, in `lead_engine/rules.py`):** a lead is URGENT when its machine and subsystem have a "
                        "**Critical alert that is still Active**. Nothing else makes a lead urgent.\n\n"
                        "**What it does:** urgent leads sit at the top of this queue, above higher-scoring leads. "
                        "They also get a red URGENT badge on Lead detail.\n\n"
                        "**It is separate from the score.** The score has its own 15 'urgency' points for time-sensitive leads "
                        "(overdue maintenance, contract renewal, an inspection saying act before use). Those points never set the URGENT flag.")
            tel = r.ds.telematics
            crit = tel[(tel["severity_rank"] >= 4) & (tel["event_status"].astype(str).str.lower() == "active")]
            if crit.empty:
                st.info("No Critical active alerts in the data.")
            else:
                rows = []
                for _, e in crit.iterrows():
                    res = r.results.get(e["asset_id"])
                    ds_ = [d for d in (res.decisions if res else []) if d.subsystem == e["subsystem"]]
                    rows.append({"Alert": e["event_id"], "Machine": e["asset_id"], "Subsystem": e["subsystem"],
                                 "Machine outcome": LABEL.get(res.outcome, (res.outcome,))[0] if res else "",
                                 "Urgent lead?": "Yes" if any(d.urgent and d.outcome == "LEAD" for d in ds_) else "No",
                                 "Why": ds_[0].reason if ds_ else (res.decisions[0].reason if res and res.decisions else "")})
                st.markdown("**Critical active alerts in the data now**")
                st.dataframe(pd.DataFrame(rows), hide_index=True, column_config={"Why": st.column_config.TextColumn(width="large")})
                st.caption("A Critical alert only makes a lead urgent if the machine passes the gates first (ownership, consent, warranty, "
                           "open repair). If it does not, the machine goes to review or is held back and no urgent lead exists.")
            st.caption("To see an urgent lead: sidebar, Fast lane demo, inject a Critical alert on a machine that is a lead.")
        st.caption(f"**Outcome {LABEL['LEAD'][0]}:** {MEANING['LEAD']}. The other 8 outcomes (machines that did not become leads) "
                   "are explained in the **All machines** tab.")

    # ------------------------------------------------------------------ detail
    with tab_d:
        lead_detail.render(ctx, leads)

    # ------------------------------------------------------------------ copilot
    with tab_c:
        copilot_view.render(ctx)

    # ------------------------------------------------------------------ machines / outcomes / dq
    with tab_m:
        machines_view.render(ctx)

    with tab_o:
        st.markdown("**Approvals**")
        st.dataframe(pd.DataFrame(store.table("approvals")), hide_index=True)
        st.markdown("**Outcomes** (linked back to signal IDs)")
        st.dataframe(pd.DataFrame(store.table("outcomes")), hide_index=True)

    with tab_dq:
        dq_view.render(ctx)
