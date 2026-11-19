"""Data quality tab: summary, issue types with suggested actions, and a filterable, machine-linked detail table."""
from __future__ import annotations

import re

import altair as alt
import pandas as pd
import streamlit as st

from .machines_view import LABEL

SEV = {"WARN": "🟠 Warning", "INFO": "🔵 Info"}
# (pattern on the issue text) -> (issue type, suggested action). Wording stays factual: the log itself is unchanged.
TYPES = [
    (r"^Contract starts before machine install date", "Contract starts before install date",
     "Ask the contract owner to confirm the start date in the source system."),
    (r"^Status .*\(BR01\)", "Machine status or ownership not eligible (BR01)",
     "Confirm status and owner; the engine already blocks outreach (suppressed or review task)."),
    (r"^Last Service Date older than completed repair order", "Last service date older than a completed repair",
     "Update the asset's service date; do not rely on the date alone for a maintenance offer (BR09)."),
    (r"^Identical same-day events", "Duplicate telematics events",
     "No action needed; the engine counts identical same-day events once."),
]


def _classify(issue: str) -> tuple[str, str]:
    for pat, name, action in TYPES:
        if re.search(pat, issue):
            return name, action
    return issue, "Review with the data owner."


def _machine_lookup(r) -> dict[str, str]:
    ds = r.ds
    m = {a: a for a in r.results}
    m.update(dict(zip(ds.contracts["contract_id"], ds.contracts["asset_id"])))
    m.update(dict(zip(ds.telematics["event_id"], ds.telematics["asset_id"])))
    return m


def _frame(r) -> pd.DataFrame:
    look = _machine_lookup(r)
    rows = []
    for x in r.ds.dq_log:
        kind, action = _classify(x["issue"])
        aid = look.get(str(x["record_id"]).split(",")[0].strip(), "")  # a finding can list several IDs
        outcome = LABEL.get(r.results[aid].outcome, (r.results[aid].outcome,))[0] if aid in r.results else ""
        rows.append({"Severity": SEV.get(x["severity"], x["severity"]), "Type": kind, "Entity": x["entity"],
                     "Record": x["record_id"], "Machine": aid, "Machine outcome": outcome, "Detail": x["issue"],
                     "Suggested action": action, "_sev": x["severity"]})
    return pd.DataFrame(rows)


def render(ctx: dict) -> None:
    r = ctx["r"]
    df = _frame(r)
    if df.empty:
        st.success("No data-quality findings.")
        return

    st.caption("Findings logged while loading the Excel extracts. They do not stop the run; the engine either "
               "handles them (as the rule noted) or they are listed here for the data owner.")

    # ------------------------------------------------------------ tiles
    warn = int((df["_sev"] == "WARN").sum())
    lead_hit = df[(df["_sev"] == "WARN") & df["Machine outcome"].str.contains("Lead", na=False)]["Machine"].nunique()
    t = st.columns(4)
    t[0].metric("Findings", len(df))
    t[1].metric("Warnings", warn, "need attention", delta_color="off")
    t[2].metric("Info", len(df) - warn, "handled by the engine", delta_color="off")
    t[3].metric("Machines affected", df["Machine"].replace("", pd.NA).nunique(),
                f"{lead_hit} with a lead" if lead_hit else None, delta_color="off")

    # ------------------------------------------------------------ by type
    st.markdown("#### What was found")
    by_type = (df.groupby(["Type", "_sev", "Suggested action"], as_index=False).size()
                 .rename(columns={"size": "Count"}).sort_values(["_sev", "Count"], ascending=[False, False]))
    by_type["Severity"] = by_type["_sev"].map(SEV)
    left, right = st.columns([3, 2])
    with left:
        st.dataframe(by_type[["Severity", "Type", "Count", "Suggested action"]], hide_index=True,
                     column_config={"Suggested action": st.column_config.TextColumn(width="large"),
                                    "Type": st.column_config.TextColumn(width="medium"),
                                    "Count": st.column_config.NumberColumn(width="small")})
    with right:
        order = list(by_type["Type"])
        chart = alt.Chart(by_type).encode(
            y=alt.Y("Type:N", sort=order, title=None, axis=alt.Axis(labelLimit=260, labelFontSize=12, ticks=False, domain=False)),
            x=alt.X("Count:Q", title=None, axis=None, scale=alt.Scale(domain=[0, int(by_type["Count"].max()) * 1.15])),
            color=alt.Color("_sev:N", legend=None, scale=alt.Scale(domain=["WARN", "INFO"], range=["#d9822b", "#3b82c4"])),
            tooltip=["Type", "Count", "Severity"])
        st.altair_chart((chart.mark_bar(size=20, cornerRadiusEnd=4) +
                         chart.mark_text(align="left", dx=6, fontWeight="bold").encode(text="Count:Q"))
                        .properties(height=44 * len(by_type)).configure_view(stroke=None))

    # ------------------------------------------------------------ detail
    st.markdown("#### All findings")
    f1, f2, f3 = st.columns([2, 2, 3])
    sevs = f1.multiselect("Severity", list(SEV.values()), default=list(SEV.values()), key="dq-sev")
    types = f2.multiselect("Type", sorted(df["Type"].unique()), default=sorted(df["Type"].unique()), key="dq-type")
    text = f3.text_input("Search", placeholder="record, machine, text...", key="dq-search")
    view = df[df["Severity"].isin(sevs) & df["Type"].isin(types)]
    if text.strip():
        hay = view[["Record", "Machine", "Detail", "Type", "Machine outcome"]].astype(str).agg(" | ".join, axis=1).str.lower()
        view = view[hay.str.contains(text.strip().lower(), regex=False)]
    shown = view.drop(columns=["_sev"]).reset_index(drop=True)
    st.caption(f"Showing **{len(shown)}** of {len(df)} findings.")
    st.dataframe(shown, hide_index=True, column_config={
        "Severity": st.column_config.TextColumn(width="small"), "Entity": st.column_config.TextColumn(width="small"),
        "Record": st.column_config.TextColumn(width="small"), "Machine": st.column_config.TextColumn(width="small"),
        "Machine outcome": st.column_config.TextColumn(width="medium"),
        "Detail": st.column_config.TextColumn(width="large"),
        "Suggested action": st.column_config.TextColumn(width="large")})
    st.download_button("Download findings (CSV)", shown.to_csv(index=False).encode("utf-8"),
                       "data_quality_findings.csv", "text/csv")
