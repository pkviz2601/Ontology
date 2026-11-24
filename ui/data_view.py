"""About Project > Data: the source workbook in business terms. What each sheet holds, how big it is, which rules use it,
how clean it is, and the raw rows themselves. Row counts and quality figures are read live from the loaded data."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .machines_view import MEANING

# sheet -> (what it holds, used for). Row counts are live; the text is the business description.
SHEETS = {
    "Business Rules": ("The written rules BR01 to BR15", "Source of the rule logic"),
    "Offers": ("Offer name, eligibility, limitation", "Recommended action and the 'tell the customer' warning"),
    "Dealers": ("Dealer, region, lead-owner role", "Routing (BR02)"),
    "Customers": ("Customer, industry, assigned dealer", "Owner of each machine"),
    "Contact Consent": ("Permitted channels, Do Not Contact, Account Manager Only", "Consent gate (BR03)"),
    "Assets": ("Machine model, hours, status, service due", "Eligibility (BR01), maintenance (BR09)"),
    "Coverage Contracts": ("Warranty end, service contract dates", "Warranty routing (BR13), contracts (BR10 to BR12)"),
    "Telematics Events": ("Machine alerts with severity and status", "Evidence and urgency (BR08)"),
    "Repair Orders": ("Complaint, finding, status, estimate", "Evidence, open-repair suppression (BR05)"),
    "Inspections": ("Technician observation and recommendation", "Evidence"),
    "Quotations": ("Quote amount, status, last follow-up", "Quote handling (BR06, BR07)"),
    "Engagement History": ("Past customer contacts and outcomes", "Evidence, re-engagement"),
}
# sheet -> date column used for the date-span column
DATES = {"Telematics Events": "Event Timestamp", "Repair Orders": "Open Date", "Inspections": "Inspection Date",
         "Quotations": "Created Date", "Engagement History": "Engagement Date", "Assets": "Install Date"}


@st.cache_data(show_spinner=False, max_entries=4)
def _raw(path: str, stamp: str) -> dict[str, pd.DataFrame]:
    """The sheets exactly as they arrive, for the catalogue below.

    `stamp` is the workbook fingerprint and is not used in the body: it is in the signature so
    that editing the workbook invalidates this cache too. Keying on the path alone meant this
    page kept showing the pre-edit sheets after the engine had already moved on.
    """
    return pd.read_excel(path, sheet_name=None)


def render(ctx: dict) -> None:
    r = ctx["r"]
    ds, cfg = r.ds, r.cfg
    raw = _raw(str(cfg.data_file), cfg.data_signature())
    st.subheader("The data behind the engine")
    st.markdown("Everything starts from **one Excel workbook with 12 sheets**. The engine reads it, cleans it, and connects the sheets "
                "around each machine. Nothing is typed in by hand and the original sheets are never edited.")

    total = sum(len(raw[s]) for s in SHEETS if s in raw)
    dq = pd.DataFrame(ds.dq_log)
    k = st.columns(5)
    k[0].metric("Sheets", len(SHEETS))
    k[1].metric("Records loaded", total)
    k[2].metric("Machines", len(ds.assets))
    k[3].metric("Customers / dealers", f"{len(ds.customers)} / {len(ds.dealers)}")
    k[4].metric("Data-quality findings", len(dq))

    # ------------------------------------------------------------ catalogue
    st.markdown("#### What each sheet holds")
    rows = []
    for s, (what, used) in SHEETS.items():
        df = raw.get(s)
        span = "-"
        if df is not None and s in DATES and DATES[s] in df:
            d = pd.to_datetime(df[DATES[s]], errors="coerce").dropna()
            if len(d):
                span = f"{d.min():%d %b %Y} to {d.max():%d %b %Y}"
        rows.append({"Sheet": s, "Rows": len(df) if df is not None else 0, "What it holds": what, "Used for": used,
                     "Date span": span, "Columns": len(df.columns) if df is not None else 0})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"What it holds": st.column_config.TextColumn(width="large"),
                                "Used for": st.column_config.TextColumn(width="large"),
                                "Date span": st.column_config.TextColumn(width="medium")})
    st.caption("Row counts are read from the workbook now. Date span is the earliest to latest record on the sheet.")

    # ------------------------------------------------------------ how the sheets connect
    st.markdown("#### How the sheets connect")
    st.markdown(
        "- **Dealer, Customer, Machine (Asset)** is the spine. Every other sheet hangs off the machine.\n"
        "- **Telematics, Repair Orders, Inspections, Quotations** are the *evidence*. On their own each row is only a signal; "
        "the engine groups those on the same machine and subsystem within 45 days (BR04).\n"
        "- **Contact Consent, Coverage Contracts, Offers, Business Rules** are the *gates and guidance*: who may be contacted, "
        "what is covered, what can be offered.\n"
        "- **Engagement History** shows who has already talked to the customer, so we do not repeat a conversation.")

    # ------------------------------------------------------------ the shape of the evidence
    st.markdown("#### What the evidence looks like")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Alerts by severity** (telematics)")
        sev = raw["Telematics Events"]["Severity"].value_counts()
        st.bar_chart(sev.reindex([x for x in ["Critical", "High", "Medium", "Low", "Info"] if x in sev.index]), horizontal=True)
        st.markdown("**Quotes by status**")
        st.bar_chart(raw["Quotations"]["Status"].value_counts(), horizontal=True)
    with c2:
        st.markdown("**Repair orders by status**")
        st.bar_chart(raw["Repair Orders"]["Status"].value_counts(), horizontal=True)
        st.markdown("**Machines by operational status**")
        st.bar_chart(raw["Assets"]["Operational Status"].value_counts(), horizontal=True)

    # ------------------------------------------------------------ outcomes
    st.markdown("#### What each outcome means")
    n = r.machine_table()["outcome"].value_counts()
    st.dataframe(pd.DataFrame([{"Outcome": o, "Meaning": m, "Machines on this run": int(n.get(o, 0))} for o, m in MEANING.items()]),
                 hide_index=True, width="stretch", column_config={"Meaning": st.column_config.TextColumn(width="large")})
    st.caption("When a machine has several candidates the priority is REVIEW, WARRANTY_REVIEW, LEAD, ATTACH_TO_REPAIR, "
               "BEING_WORKED, WON, DEFERRED, SUPPRESSED, NO_LEAD. Machines with no candidate at all count as NO_LEAD.")

    # ------------------------------------------------------------ quality
    st.markdown("#### How clean is it")
    if dq.empty:
        st.success("No data-quality findings.")
    else:
        a, b = st.columns([1, 2])
        with a:
            st.dataframe(dq["severity"].value_counts().rename_axis("Severity").reset_index(name="Findings"), hide_index=True)
            st.dataframe(dq["entity"].value_counts().rename_axis("Entity").reset_index(name="Findings"), hide_index=True)
        with b:
            st.dataframe(dq.rename(columns={"severity": "Severity", "entity": "Entity", "record_id": "Record", "issue": "Issue"}),
                         hide_index=True, width="stretch", height=300,
                         column_config={"Issue": st.column_config.TextColumn(width="large")})
        st.caption("Findings never change the data. They are logged, and where a problem would make a lead unsafe "
                   "(for example a customer mismatch) the machine goes to human review instead of becoming a lead.")

    # ------------------------------------------------------------ raw viewer
    st.markdown("#### Browse the raw rows")
    pick = st.selectbox("Sheet", list(SHEETS), key="data-tab-sheet")
    df = raw[pick]
    q = st.text_input("Filter rows containing", key="data-tab-filter", placeholder="e.g. AST013, Hydraulics, Critical")
    if q:
        mask = df.astype(str).apply(lambda col: col.str.contains(q, case=False, regex=False)).any(axis=1)
        df = df[mask]
    st.caption(f"{len(df)} row(s) shown · read-only view of the original sheet")
    st.dataframe(df, hide_index=True, width="stretch")
