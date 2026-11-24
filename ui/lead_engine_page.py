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
              help="Urgent means the lead cannot wait: a Critical active alert, an inspection saying act before further "
                   "use, service overdue by hours, or a contract about to expire. Urgent leads are pinned to the top of "
                   "the queue. It is a count, not a button. To create one, use the Live Demo page.")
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
        with st.expander("How URGENT works"):
            st.markdown("**A lead is URGENT when it cannot wait.** Four things make it urgent, decided in one place, "
                        "`score_cluster` in `lead_engine/scoring.py`:\n\n"
                        "- a **Critical alert that is still Active** on this machine and subsystem (BR08);\n"
                        "- an inspection that says act **before** further use, or **immediately**;\n"
                        "- scheduled service **overdue by hours**, not merely by date (BR09);\n"
                        "- a service contract inside its **renewal window** (BR12).\n\n"
                        "**What it does:** urgent leads sit at the top of this queue, above higher-scoring leads, and get "
                        "a red URGENT badge on Lead detail.\n\n"
                        "**The badge and the score agree.** The same verdict awards the 15 urgency points in the score "
                        "breakdown and sets the flag, so a lead can never show urgency points while the badge says it can wait.")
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
            st.caption("To see an urgent lead: open the **Live Demo** page and inject a Critical alert on a machine that "
                       "is already a lead, or apply the warranty scenario.")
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
