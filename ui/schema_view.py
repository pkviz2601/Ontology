"""About Project > Data schema: ER diagram, source-to-table map, live data dictionary, SQLite schema, output files."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from lead_engine.config import PROJECT_ROOT

from . import diagrams

# ontology name -> (Dataset attribute, source sheet, primary key). Names match the ontology node classes.
TABLES = {
    "Dealer": ("dealers", "Dealers", "dealer_id"),
    "Customer": ("customers", "Customers", "customer_id"),
    "Consent": ("consent", "Contact Consent", "customer_id"),
    "Asset": ("assets", "Assets", "asset_id"),
    "Warranty": ("warranty", "Coverage Contracts (base warranty columns)", "asset_id"),
    "Contract": ("contracts", "Coverage Contracts (contract columns)", "contract_id"),
    "Telematics": ("telematics", "Telematics Events (excluding HOURS rows)", "event_id"),
    "MeterReading": ("meter_readings", "Telematics Events (HOURS rows)", "event_id"),
    "RepairOrder": ("repair_orders", "Repair Orders", "repair_order_id"),
    "Inspection": ("inspections", "Inspections", "inspection_id"),
    "Quote": ("quotes", "Quotations", "quote_id"),
    "Engagement": ("engagements", "Engagement History", "engagement_id"),
    "Offer": ("offers", "Offers", "offer_id"),
}
# columns the loader adds or recodes (from lead_engine/ingest.py), with how they are made
DERIVED = {
    "consent": {"restriction": "contact_restriction upper-cased (STANDARD, DO_NOT_CONTACT, ACCOUNT_MANAGER_ONLY)",
                "email_permitted": "Yes/No converted to true/false", "phone_permitted": "Yes/No converted to true/false"},
    "assets": {"age_years": "(as-of date - install date) / 365.25", "hours_best": "larger of master hours and latest meter reading"},
    "warranty": {"warranty_active": "base warranty end >= as-of date"},
    "contracts": {"status_calc": "Active if contract end >= as-of date, else Expired"},
    "telematics": {"severity_rank": "Info 0, Low 1, Medium 2, High 3, Critical 4", "subsystem": "General mapped to General Service; Usage dropped"},
    "meter_readings": {"hours": "measured value of HOURS events", "reading_date": "event date of HOURS events"},
    "repair_orders": {"work_state": "Completed DONE, In Progress OPEN, Closed CLOSED (DECLINED if a decline reason exists)",
                      "decline_code": "BUDGET / NO_RESPONSE / DEFERRED", "is_baseline": "ID prefix ROH = routine history"},
    "inspections": {"is_baseline": "ID prefix INH = routine history", "actionable": "recommendation is not a continue-as-normal note"},
    "quotes": {"loss_code": "BUDGET / NO_RESPONSE / DEFERRED", "days_since_followup": "as-of date - last follow-up date",
               "is_valid": "valid-until >= as-of date"},
}
SQLITE_NOTES = {"decisions": "One row per evaluated cluster: outcome, dealer, offer, score, full JSON payload with rules and evidence.",
                "approvals": "The human decision on a lead: who, role, approve or reject, reason, channel, time.",
                "outcomes": "Result after follow-up (WON / LOST / DEFERRED, value), linked to the source signal IDs.",
                "llm_usage": "Every GPT-4o call: feature, model, input/output tokens, latency, success. Drives the cost page.",
                "llm_eval": "Saved results of live GPT-4o evaluations."}


def _entities(ds) -> dict[str, dict]:
    out = {}
    for name, (attr, _sheet, pk) in TABLES.items():
        df = getattr(ds, attr)
        fks = [c for c in df.columns if c.endswith("_id") and c != pk]
        out[name] = {"pk": pk, "fks": fks, "others": len(df.columns) - 1 - len(fks), "rows": len(df)}
    return out


def render(ctx: dict) -> None:
    r = ctx["r"]
    ds, store = r.ds, ctx["store"]
    st.subheader("Data schema")
    st.markdown("Twelve data sheets (plus Business Rules and Offers) from the case workbook are loaded read-only, typed, "
                "normalised and checked. Below: how the clean tables relate, what each column means, and what the engine stores.")

    # ------------------------------------------------------------ ERD
    st.markdown("#### Entity relationships")
    ent = _entities(ds)
    st.graphviz_chart(diagrams.erd({k: v for k, v in ent.items() if k != "Offer"}))
    st.caption("🔑 primary key · → foreign key. Offer is a reference list used by the rules to recommend an action, so it is not linked by a key. "
               "Each relationship is also an edge in the ontology graph.")

    # ------------------------------------------------------------ source map
    st.markdown("#### From Excel sheet to clean table")
    rows = []
    for name, (attr, sheet, pk) in TABLES.items():
        df = getattr(ds, attr)
        rows.append({"Entity": name, "Source sheet": sheet, "Rows": len(df), "Columns": len(df.columns), "Key": pk,
                     "Derived columns": ", ".join(DERIVED.get(attr, {})) or "-"})
    st.dataframe(pd.DataFrame(rows), hide_index=True,
                 column_config={"Source sheet": st.column_config.TextColumn(width="large"),
                                "Derived columns": st.column_config.TextColumn(width="large")})
    st.caption("Raw sheets are never edited. Column names are converted to snake_case; the Business Rules sheet is kept as text and implemented in rules.py.")

    # ------------------------------------------------------------ dictionary
    st.markdown("#### Data dictionary")
    pick = st.selectbox("Table", list(TABLES), key="schema-table")
    attr, sheet, pk = TABLES[pick]
    df = getattr(ds, attr)
    derived = DERIVED.get(attr, {})
    dd = []
    for col in df.columns:
        s = df[col]
        sample = ", ".join(str(v)[:28] for v in s.dropna().astype(str).unique()[:3])
        dd.append({"Column": col, "Type": str(s.dtype).replace("datetime64[us]", "datetime").replace("datetime64[ns]", "datetime"),
                   "Role": "Key" if col == pk else "Foreign key" if col.endswith("_id") else "",
                   "Origin": "Derived" if col in derived else "Source",
                   "Filled": f"{s.notna().mean():.0%}", "Distinct": int(s.nunique()), "Examples": sample,
                   "How derived": derived.get(col, "")})
    st.caption(f"Source: **{sheet}** · {len(df)} rows · {len(df.columns)} columns")
    st.dataframe(pd.DataFrame(dd), hide_index=True,
                 column_config={"Examples": st.column_config.TextColumn(width="large"),
                                "How derived": st.column_config.TextColumn(width="large")})

    # ------------------------------------------------------------ id conventions
    with st.expander("ID conventions in the data"):
        st.markdown("| Prefix | Meaning |\n|---|---|\n| DLR | Dealer | \n| CUS | Customer | \n| AST | Asset (machine) | \n| CTR | Service contract | \n"
                    "| TE | Telematics event (TEH = routine history) | \n| RO | Repair order (ROH = routine history) | \n"
                    "| IN | Inspection (INH = routine history) | \n| Q | Quote | \n| EN | Engagement | \n| OFF | Offer | \n| MAINT / CTR+n | Derived maintenance or contract-window signal |")

    # ------------------------------------------------------------ SQLite
    st.markdown("#### What the engine stores (SQLite)")
    st.caption(f"File: `{store_path(r)}`. Created automatically; delete it to start with empty approvals.")
    cols = st.columns(5)
    for col, table in zip(cols, ["decisions", "approvals", "outcomes", "llm_usage", "llm_eval"]):
        with col:
            with st.container(border=True):
                n = store.con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608 (fixed names)
                st.markdown(f"**{table}** · {n} rows")
                st.caption(SQLITE_NOTES[table])
                info = store.con.execute(f"PRAGMA table_info({table})").fetchall()
                st.dataframe(pd.DataFrame([{"column": i[1], "type": i[2] or "TEXT", "key": "PK" if i[5] else ""} for i in info]),
                             hide_index=True)

    # ------------------------------------------------------------ outputs + config
    st.markdown("#### Files the pipeline writes and reads")
    files = []
    for rel, what in [("outputs/leads.csv", "Ranked leads with evidence and approvals needed"),
                      ("outputs/machine_decisions.csv", "Outcome and reason for all 40 machines"),
                      ("outputs/dq_log.csv", "Data-quality findings"),
                      ("outputs/lead_explanations.md", "BR15 explanation for every lead"),
                      ("outputs/lead_engine.db", "SQLite database"),
                      ("config.yaml", "Windows, thresholds, weights, LLM settings (read)"),
                      ("rules_custom.yaml", "Edits and custom rules saved from the dashboard (read, optional)"),
                      (".env", "Azure OpenAI keys (read, git-ignored)")]:
        p = PROJECT_ROOT / rel
        files.append({"File": rel, "Purpose": what, "Exists": "yes" if p.exists() else "no",
                      "Size (KB)": round(p.stat().st_size / 1024, 1) if p.exists() else None})
    st.dataframe(pd.DataFrame(files), hide_index=True, column_config={"Purpose": st.column_config.TextColumn(width="large")})


def store_path(r) -> str:
    try:
        return str(r.cfg.sqlite_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
    except ValueError:
        return str(r.cfg.sqlite_path)
