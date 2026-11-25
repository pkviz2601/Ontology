"""Page 4 - Live Demo: change the data, watch the engine change its mind.

Nothing on this page is staged. Each scenario copies the shipped workbook, writes one cell with
openpyxl and points the dashboard at the copy; the engine then re-reads it and re-runs all forty
machines, which takes about a third of a second. If the rules did not actually change their mind,
nothing on screen moves.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from lead_engine import scenarios as sc
from lead_engine.config import load_config
from lead_engine.engine import run
from lead_engine.source import SourceError

from . import runtime
from .machines_view import LABEL

SUBSYSTEMS = ["Hydraulics", "Cooling", "Engine", "Electrical", "Powertrain", "Brakes", "Tires", "Attachment"]

# The five machines that between them exercise every kind of answer the engine can give.
TOUR = [
    ("AST005", "Evidence the engine refuses to sell", "A Critical hydraulic alert, under warranty (BR13)"),
    ("AST001", "The strongest lead on the board", "Re-engagement after a budget decline (BR07)"),
    ("AST020", "Already being dealt with", "Open repair on the same subsystem (BR05)"),
    ("AST010", "Permission before priority", "Account-Manager-Only customer (BR03)"),
    ("AST009", "A hard no", "Do Not Contact (BR03)"),
]


@st.cache_data(show_spinner=False)
def _baseline(as_of: str, stamp: str) -> dict[str, str]:
    """Outcomes from the SHIPPED workbook, so a scenario can be shown as a difference."""
    return {a: m.outcome for a, m in run(load_config(as_of_date=as_of)).results.items()}


def _badge(outcome: str) -> str:
    return LABEL.get(outcome, (outcome, ""))[0]


def _machine_row(r, asset_id: str) -> dict:
    res = r.results.get(asset_id)
    if res is None:
        return {"Machine": asset_id, "Outcome": "not in this workbook"}
    main = next((d for d in res.decisions if d.outcome == res.outcome), res.decisions[0])
    lead = next((d for d in res.decisions if d.outcome == "LEAD"), None)
    return {"Machine": asset_id, "Customer": main.customer_name, "Outcome": _badge(res.outcome),
            "Why": main.reason, "Score": lead.score if lead else None,
            "Band": lead.band if lead else "", "Urgent": "🔴 yes" if lead and lead.urgent else "",
            "Approval needed": " + ".join(lead.approvals_required) if lead else ""}


def render(ctx: dict) -> None:
    r, as_of, store = ctx["r"], ctx["as_of"], ctx["store"]
    cfg = r.cfg
    injected_key, watch_key = ctx["injected_key"], ctx["watch_key"]

    st.title("Live Demo")
    st.caption("Every control here edits real data or adds real evidence, then re-runs the whole rules engine. "
               "Forty machines take about a third of a second, so the board moves while you watch.")

    # ------------------------------------------------------------------ status strip
    leads = r.leads
    modified = ctx["source"].modified()
    k = st.columns(5)
    k[0].metric("Workbook", ctx["source"].label.replace(" (scenario)", "").replace(" (uploaded)", ""),
                help=f"Full path: {ctx['source'].path}")
    k[1].metric("Last written", f"{modified:%H:%M:%S}" if modified is not None else "—",
                help="Save the workbook in Excel and this moves. Turn on Watch file in the sidebar to refresh automatically.")
    k[2].metric("Leads", len(leads))
    k[3].metric("Urgent", sum(1 for d in leads if d.urgent))
    k[4].metric("Watching", "every 3s" if st.session_state.get(watch_key) else "off")

    if ctx["source"].kind != "workbook":
        st.warning(f"Running against **{ctx['source'].label}**, not the shipped workbook. "
                   "Use *Back to the shipped workbook* in the sidebar to return.", icon=":material/science:")

    tour, change, inject, travel, reset = st.tabs(
        ["Five machines", "Change the data", "Inject an alert", "Time travel", "Reset"])

    # ------------------------------------------------------------------ 1. the tour
    with tour:
        st.markdown("Five machines, five different answers. Each one is the engine refusing to do the obvious thing "
                    "for a reason it can name.")
        rows = []
        for asset_id, headline, rule in TOUR:
            row = _machine_row(r, asset_id)
            row = {"Machine": row["Machine"], "What it shows": headline, **{k2: v for k2, v in row.items() if k2 != "Machine"},
                   "Rule": rule}
            rows.append(row)
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={"What it shows": st.column_config.TextColumn(width="medium"),
                                    "Why": st.column_config.TextColumn(width="large"),
                                    "Rule": st.column_config.TextColumn(width="medium")})
        st.caption("Open **Lead Engine → All machines** for the full rule trace on any of them.")

    # ------------------------------------------------------------------ 2. scenarios
    with change:
        st.markdown("Each scenario copies the shipped workbook, changes **one cell**, and re-runs. "
                    "The shipped file is never written to.")
        base = _baseline(as_of, load_config(as_of_date=as_of).data_signature())

        for scenario in sc.SCENARIOS:
            now = r.results.get(scenario.asset_id)
            live = now.outcome if now else "?"
            with st.container(border=True):
                head, act = st.columns([5, 1.4], vertical_alignment="center")
                head.markdown(f"**{scenario.title}** · `{scenario.asset_id}` · {scenario.rule}")
                head.caption(scenario.story)
                head.markdown(f"Now: {_badge(live)} → expected after the edit: {_badge(scenario.expect)}")
                head.code(scenario.summary, language=None)
                if act.button("Apply", key=f"sc-{scenario.key}", width="stretch", icon=":material/play_arrow:"):
                    try:
                        new = sc.apply(scenario, cfg, runtime.session_dir(cfg, "scenarios"))
                    except (SourceError, OSError) as exc:
                        st.error(str(exc))
                    else:
                        st.session_state["data_file_override"] = str(new.path)
                        st.session_state["demo_last_scenario"] = scenario.key
                        ctx["reload"]()
                        st.rerun()

        applied = st.session_state.get("demo_last_scenario")
        if applied and applied in sc.BY_KEY:
            changed = [{"Machine": a, "Before": _badge(base[a]), "After": _badge(m.outcome)}
                       for a, m in sorted(r.results.items())
                       if a in base and base[a] != m.outcome]
            st.subheader(f"What changed: {sc.BY_KEY[applied].title}")
            if changed:
                st.dataframe(pd.DataFrame(changed), hide_index=True, width="stretch")
                st.caption(f"{len(changed)} machine(s) reached a different outcome. One cell, re-evaluated against "
                           "every rule - nothing here is hard-coded to the demo.")
            else:
                st.info("No machine reached a different outcome. The rules did not change their mind.")

    # ------------------------------------------------------------------ 3. fast lane
    with inject:
        st.markdown("Add a live telematics alert to one machine and re-evaluate it. The alert is kept for **your "
                    "session only** - it never touches the workbook, the database or anyone else's screen - and it "
                    "survives a data refresh, so the demo can carry on after the workbook changes.")
        c1, c2, c3, c4 = st.columns([2, 2, 1.4, 1.2], vertical_alignment="bottom")
        asset = c1.selectbox("Machine", r.ontology.machine_ids(),
                             index=r.ontology.machine_ids().index("AST001") if "AST001" in r.ontology.machine_ids() else 0)
        subsystem = c2.selectbox("Subsystem", SUBSYSTEMS)
        severity = c3.selectbox("Severity", ["Critical", "High", "Medium", "Low"])
        if c4.button("Inject", width="stretch", icon=":material/bolt:"):
            from lead_engine.engine import simulated_alert
            store_ = st.session_state.setdefault(injected_key, {})
            history = store_.setdefault(asset, [])
            history.append(simulated_alert(asset, subsystem, f"{subsystem} fault", cfg.as_of, severity, len(history)))
            st.rerun()

        current = st.session_state.get(injected_key) or {}
        if current:
            st.markdown("**Simulated evidence in this session**")
            st.dataframe(pd.DataFrame([{"Machine": a, "Signal": s.signal_id, "Subsystem": s.subsystem,
                                        "Summary": s.summary, "Outcome now": _badge(r.results[a].outcome)}
                                       for a, sigs in current.items() for s in sigs]),
                         hide_index=True, width="stretch")
            if st.button("Remove all simulated alerts", icon=":material/delete:"):
                st.session_state.pop(injected_key, None)
                st.rerun()
            st.caption("A gate still wins. Injecting a Critical alert on a Do Not Contact customer, a machine under "
                       "warranty or one with an open repair changes nothing - which is the point.")
        else:
            st.info("Nothing injected yet. `AST001` + `Cooling` + `Critical` turns the top lead urgent; "
                    "`AST009` shows a Critical alert being refused outright.")

    # ------------------------------------------------------------------ 4. time travel
    with travel:
        st.markdown("Every rule window - 14-day quote follow-up, 30-day budget decline, 45-day consolidation, "
                    "60-day renewal - is measured from the as-of date in the sidebar. Moving it re-runs history.")
        dates = ["2026-09-15", "2026-11-03", "2026-12-20", "2027-02-01"]
        counts = []
        for d in dates:
            try:
                rr = run(load_config(as_of_date=d))
                counts.append({"As-of": d, "Leads": len(rr.leads),
                               "Urgent": sum(1 for x in rr.leads if x.urgent),
                               "Being worked": sum(1 for m in rr.results.values() if m.outcome == "BEING_WORKED"),
                               "Deferred": sum(1 for m in rr.results.values() if m.outcome == "DEFERRED"),
                               "Suppressed": sum(1 for m in rr.results.values() if m.outcome == "SUPPRESSED")})
            except Exception as exc:  # a scenario workbook may not cover every date
                counts.append({"As-of": d, "Leads": f"error: {type(exc).__name__}"})
        st.dataframe(pd.DataFrame(counts), hide_index=True, width="stretch")
        st.caption("Consent, ownership and warranty outcomes barely move: they are facts about the customer and the "
                   "machine, not about time. Quote and decline outcomes move a lot, because they are windows.")

    # ------------------------------------------------------------------ 5. reset
    with reset:
        st.markdown("Put everything back.")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Data and simulated evidence**")
            if st.button("Reset the demo", width="stretch", icon=":material/restart_alt:"):
                st.session_state.pop("data_file_override", None)
                st.session_state.pop(injected_key, None)
                st.session_state.pop("demo_last_scenario", None)
                ctx["reload"]()
                st.rerun()
            st.caption("Returns to the shipped workbook and removes every simulated alert. "
                       "Approvals and outcomes are left alone - they are the audit trail.")
        with c2:
            st.markdown("**Approvals recorded during the demo**")
            approvals = store.table("approvals")
            st.metric("Approval records", len(approvals))
            st.caption("These are deliberately not deletable from the dashboard. The approvals table is append-only: "
                       "it is the record of who authorised contact with a customer, and a demo is not a reason to "
                       f"rewrite it. Delete `{cfg.sqlite_path.name}` to start completely clean.")

        with st.expander("Check: do the scenarios still do what they claim?"):
            st.caption("Runs every scenario against the current engine and compares the outcome with the one the "
                       "scenario promises. This is how the page stays honest when a rule changes.")
            if st.button("Run the check", icon=":material/fact_check:"):
                with st.status("Applying each scenario and re-running the engine...", expanded=True) as status:
                    try:
                        rows = sc.verify(load_config(as_of_date=as_of))
                    except (SourceError, OSError) as exc:
                        status.update(label=str(exc), state="error")
                    else:
                        ok = all(x["ok"] for x in rows)
                        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
                        status.update(label="All scenarios behave as described" if ok
                                      else "Some scenarios no longer match their description",
                                      state="complete" if ok else "error")

    st.divider()
    st.caption(f"Source: `{ctx['source'].path}` · fingerprint `{ctx['stamp']}` · "
               f"{len(r.results)} machines evaluated · as-of {cfg.as_of:%d %b %Y}")
