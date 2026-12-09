"""About Project > Process and ROI: AS-IS manual process vs TO-BE DealerPulse process, effort, ease of build, and return."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from . import process_content as pc


def _money(x: float) -> str:
    return f"${x:,.0f}"


def render(ctx: dict) -> None:
    r = ctx["r"]
    machines = r.machine_table()
    out = machines["outcome"].value_counts().to_dict()
    n, leads, reviews = len(machines), out.get("LEAD", 0), out.get("REVIEW", 0) + out.get("WARRANTY_REVIEW", 0)
    sh = pc.shares(n, leads, reviews)

    st.subheader("Process: before and after DealerPulse")
    st.markdown("**Process:** one machine going from raw signals to a dealer follow-up a person has approved. "
                "**Today (AS-IS)** a dealer rep does this by hand across several systems. **With DealerPulse (TO-BE)** engine stages and "
                "AI skills do the gathering, checking, scoring and drafting; people only decide.")
    st.caption(f"Live shares from the engine run: {sh['lead']:.0%} of machines become a lead ({leads} of {n}) and {sh['review']:.0%} stop for a "
               f"review ({reviews}). Step times, rates and build days are illustrative estimates for discussion; replace them with measured values.")

    with st.expander("Assumptions (edit; everything below recalculates)", expanded=False):
        c = st.columns(4)
        a = {
            "machines": c[0].number_input("Machines in scope", 1, 100000, pc.DEFAULTS["machines"], key="pr-machines",
                                          help="The demo workbook has 40. Set your real portfolio size."),
            "cycles": c[1].number_input("Review cycles per year", 1, 365, pc.DEFAULTS["cycles"], key="pr-cycles"),
            "rate_hour": c[2].number_input("Staff cost per hour (USD)", 1.0, 500.0, pc.DEFAULTS["rate_hour"], key="pr-rate-h"),
            "day_mins": c[3].number_input("Working minutes per day", 60, 1440, pc.DEFAULTS["day_mins"], key="pr-daymins"),
        }
        d = st.columns(3)
        a["rate_day"] = d[0].number_input("Build cost per person-day (USD)", 1.0, 5000.0, pc.DEFAULTS["rate_day"], key="pr-rate-d")
        a["llm_per_lead"] = d[1].number_input("GPT-4o cost per lead (USD)", 0.0, 10.0, pc.DEFAULTS["llm_per_lead"], format="%.3f", key="pr-llm")
        a["hosting_year"] = d[2].number_input("Hosting and support per year (USD)", 0.0, 1_000_000.0, pc.DEFAULTS["hosting_year"], key="pr-host")

    asis, tobe = pc.as_is_totals(sh, a["day_mins"]), pc.to_be_totals(sh, a["day_mins"])
    human_mins = tobe["human_secs"] / 60
    cut = 1 - human_mins / asis["staff_mins"] if asis["staff_mins"] else 0
    m = st.columns(4)
    m[0].metric("Staff time per machine", f"{human_mins:.1f} min", f"was {asis['staff_mins']:.0f} min", delta_color="off")
    m[1].metric("Staff time saved", f"{cut:.0%}")
    m[2].metric("Engine time per machine", f"{tobe['agent_secs']:.0f} sec", "no waiting between steps", delta_color="off")
    m[3].metric("Time to a decision", f"{tobe['days']:.1f} days", f"was {asis['days']:.1f} days", delta_color="off")

    # ------------------------------------------------------------------ AS-IS
    st.markdown("#### AS-IS: manual process (per machine)")
    st.dataframe(pd.DataFrame([{"Step": s[0], "Step title": s[1], "Details": s[2], "Owner": s[3], "Needed for": {"all": "Every machine", "lead": "Leads",
                                "review": "Reviews"}[s[8]], "Execute (min)": s[4], "Wait for next step (min)": s[5], "Interaction": s[6],
                                "Business event": s[7], "Rules": s[9]} for s in pc.AS_IS]), hide_index=True, width="stretch",
                 column_config={"Details": st.column_config.TextColumn(width="large")})
    st.caption(f"Weighted by how often each step applies: **{asis['staff_mins']:.0f} min** of staff time and **{asis['wait_mins']:.0f} min** of waiting "
               f"per machine, about **{asis['days']:.1f} business days** from first signal to an approved lead. "
               "Result: slow, inconsistent decisions, leads that nobody can explain, and customers contacted when they should not be.")

    # ------------------------------------------------------------------ TO-BE
    st.markdown("#### TO-BE: DealerPulse agentic process (per machine)")
    st.dataframe(pd.DataFrame([{"Step": s[0], "Step title": s[1], "Details": s[2], "Owner": s[3], "Component": s[4],
                                "Needed for": {"all": "Every machine", "lead": "Leads", "review": "Reviews"}[s[10]], "Human?": "Yes" if s[7] else "No",
                                "Execute (sec)": s[5], "Wait for next step (sec)": s[6], "Interaction": s[8], "Business event": s[9], "Rules": s[11]}
                               for s in pc.TO_BE]), hide_index=True, width="stretch",
                 column_config={"Details": st.column_config.TextColumn(width="large")})
    st.caption(f"Engine and AI time **{tobe['agent_secs']:.0f} sec** per machine; expected human time **{tobe['human_secs']:.0f} sec** "
               f"(approving leads, resolving reviews, sending messages). The only waiting left is the human queue. No component contacts a customer or "
               "approves a lead on its own.")

    st.markdown("#### Summary")
    st.dataframe(pd.DataFrame([
        ("Staff time per machine", f"{asis['staff_mins']:.0f} min", f"{human_mins:.1f} min", f"{cut:.0%} less"),
        ("Engine time per machine", "-", f"{tobe['agent_secs']:.0f} sec", "new"),
        ("Waiting between steps", f"{asis['wait_mins']:.0f} min", f"{tobe['wait_mins']:.0f} min (human queue)",
         f"{1 - tobe['wait_mins'] / asis['wait_mins']:.0%} less" if asis["wait_mins"] else "-"),
        ("Elapsed time to a decision", f"{asis['days']:.1f} business days", f"{tobe['days']:.1f} business days", f"{asis['days'] - tobe['days']:.1f} days faster"),
        ("Manual steps", f"{len(pc.AS_IS)}", f"{sum(1 for s in pc.TO_BE if s[7])}", "people only decide and send"),
        ("Rules applied the same way every time", "No (memory, per rep)", "Yes (BR01-BR15, tested)", "consistent"),
        ("Every lead cites its records (BR15)", "Sometimes", "Always", "explainable"),
    ], columns=["Measure", "AS-IS", "TO-BE (DealerPulse)", "Difference"]), hide_index=True, width="stretch")

    # ------------------------------------------------------------------ effort and ease
    st.markdown("#### Effort and ease: what it took to build each piece")
    days = pc.build_days()
    st.dataframe(pd.DataFrame(pc.BUILD, columns=["Capability", "Replaces AS-IS step", "DealerPulse component", "Build effort (person-days)", "Ease", "Why"]),
                 hide_index=True, width="stretch", column_config={"Why": st.column_config.TextColumn(width="large")})
    easy = sum(b[3] for b in pc.BUILD if b[4] == "Easy")
    hard = sum(b[3] for b in pc.BUILD if b[4] == "Hard")
    st.caption(f"Total **{days} person-days**: {easy} easy, {days - easy - hard} medium, {hard} hard. The effort sits in the rules, the ontology and the guards, "
               "not in the model calls. Person-days are estimates; replace them with the real time sheet.")

    # ------------------------------------------------------------------ ROI
    st.markdown("#### Return on investment")
    x = pc.roi(sh, leads, n, a)
    k = st.columns(4)
    k[0].metric("Staff hours saved per year", f"{x['saved_hours']:,.0f}", f"{x['hours_before']:,.0f} h before, {x['hours_after']:,.0f} h after", delta_color="off")
    k[1].metric("Yearly saving", _money(x["saving"]), f"minus {_money(x['run_cost'])} run cost", delta_color="off")
    k[2].metric("Build cost", _money(x["build"]), f"{days} person-days", delta_color="off")
    k[3].metric("Payback", "never" if x["payback_months"] == float("inf") else f"{x['payback_months']:.1f} months",
                f"{x['ftes_freed']:.1f} FTE of time freed", delta_color="off")
    k2 = st.columns(2)
    k2[0].metric("Year 1 return", f"{x['roi_y1']:.0%}", "(net saving - build) / build", delta_color="off")
    k2[1].metric("3-year return", f"{x['roi_y3']:.0%}", delta_color="off")

    years = [0, 1, 2, 3]
    st.line_chart(pd.DataFrame({"Year": years, "Keep working by hand": [x["hours_before"] * a["rate_hour"] * y for y in years],
                                "DealerPulse (build + run + remaining staff time)": [x["build"] + (x["run_cost"] + x["hours_after"] * a["rate_hour"]) * y
                                                                                   for y in years]}).set_index("Year"))
    st.caption(f"Cumulative cost in USD. The lines cross where DealerPulse has paid for itself. Savings scale with the number of machines: at the demo's {n} "
               "machines the case is modest; it grows linearly with a real dealer portfolio. Not counted: faster response to critical alerts, fewer "
               "wrong contacts, consistent decisions and the audit trail. Those are real but harder to price.")
    if x["net_year"] <= 0:
        st.warning("With these assumptions the yearly saving does not cover the run cost. Raise the machines in scope or the staff cost, or lower the run cost.")
