"""Editable Business rules tab: notes on built-in rules, tunable parameters, and new custom rules (BR16+)."""
from __future__ import annotations

import copy

import pandas as pd
import streamlit as st

from lead_engine.config import _deep_merge, load_config, load_rules_file, rules_file, save_rules_file
from lead_engine.custom_rules import ACTIONS, FIELDS, OPERATORS, validate
from lead_engine.engine import run

# (label, path in config, min, max, step, kind)
PARAMS = [
    ("BR04 consolidation window (days)", ("windows", "consolidation"), 1, 365, 1),
    ("BR08 repeat-alert window (days)", ("windows", "telematics_repeat"), 1, 365, 1),
    ("BR06 quote follow-up window (days)", ("windows", "quote_followup"), 1, 365, 1),
    ("BR07 declined re-engage after (days)", ("windows", "declined_reengage"), 1, 365, 1),
    ("BR12 renewal window (days)", ("windows", "renewal"), 1, 365, 1),
    ("Recently expired contract re-offer (days)", ("windows", "recent_expiry"), 0, 365, 1),
    ("BR09 default call-back (days)", ("windows", "callback_default"), 1, 365, 1),
    ("BR10 max machine age (years)", ("contract_eligibility", "max_age_years"), 1, 40, 1),
    ("BR10 max operating hours", ("contract_eligibility", "max_hours"), 100, 100000, 100),
    ("Score: Critical severity points", ("scoring", "severity", "Critical"), 0, 60, 1),
    ("Score: High severity points", ("scoring", "severity", "High"), 0, 60, 1),
    ("Score: Medium severity points", ("scoring", "severity", "Medium"), 0, 60, 1),
    ("Score: Low severity points", ("scoring", "severity", "Low"), 0, 60, 1),
    ("Score: urgency points", ("scoring", "urgency"), 0, 40, 1),
    ("Score: max value points", ("scoring", "value_max"), 0, 40, 1),
    ("Band: High from score", ("scoring", "bands", "High"), 1, 100, 1),
    ("Band: Medium from score", ("scoring", "bands", "Medium"), 1, 100, 1),
]
EMPTY = {"id": "", "name": "", "field": None, "operator": "==", "value": "", "action": "REVIEW", "reason": "", "enabled": True}


def _get(d: dict, path: tuple) -> int:
    for p in path:
        d = d[p]
    return int(d)


def _set(d: dict, path: tuple, value: int) -> None:
    for p in path[:-1]:
        d = d.setdefault(p, {})
    d[path[-1]] = value


def _impact(base_run, params: dict, rules: list[dict]) -> tuple[int, int, pd.DataFrame]:
    """Re-run with candidate settings (not saved) and list the machines whose outcome would change."""
    cfg = load_config(as_of_date=base_run.cfg.as_of.date().isoformat())
    _deep_merge(cfg.raw, copy.deepcopy(params))
    cfg.raw["custom_rules"] = [r for r in rules if r.get("enabled", True)]
    cand = run(cfg)
    rows = []
    for aid, res in base_run.results.items():
        new = cand.results[aid].outcome
        if new != res.outcome:
            reason = next((d.reason for d in cand.results[aid].decisions if d.outcome == new), "")
            rows.append({"asset_id": aid, "before": res.outcome, "after": new, "why": reason})
    return len(base_run.leads), len(cand.leads), pd.DataFrame(rows)


def render(ctx: dict, builtin: list[tuple]) -> None:
    r, cfg = ctx["r"], ctx["r"].cfg
    saved = load_rules_file()
    if rules_file() is None:
        st.warning("Rule editing is disabled (LEAD_ENGINE_RULES_FILE is empty).")
        return

    st.caption("Three levels of change, from safest to most powerful. Every change can be previewed before saving, "
               "and the engine re-runs on save. Changes are stored in `rules_custom.yaml`; `config.yaml` is untouched.")

    # ------------------------------------------------------------ 1. built-in rules (documentation)
    st.markdown("#### 1. Built-in rules BR01-BR15")
    notes = {**{rid: desc for rid, _, desc, _ in builtin}, **saved.get("rule_notes", {})}
    df = pd.DataFrame([(rid, stage, notes[rid], res) for rid, stage, _, res in builtin],
                      columns=["Rule", "Stage", "What it does (editable note)", "Typical result"])
    edited = st.data_editor(df, hide_index=True, height=560, key="rules_notes",
                            disabled=["Rule", "Stage", "Typical result"])
    st.info("Built-in rule **logic** is code (tested, one function per rule), so editing this text records your "
            "wording only; it does not change behaviour. To change behaviour, use sections 2 and 3, or edit `lead_engine/rules.py`.")
    if st.button("Save notes"):
        save_rules_file({**saved, "rule_notes": dict(zip(edited["Rule"], edited["What it does (editable note)"]))})
        st.success("Notes saved.")

    # ------------------------------------------------------------ 2. parameters
    st.markdown("#### 2. Tunable parameters (change how the built-in rules behave)")
    refused = cfg.raw.get("refused_overrides") or []
    if refused:
        st.warning(f"`rules_custom.yaml` tries to override {', '.join(f'`{k}`' for k in refused)}, which this "
                   "screen is not allowed to change. Those keys were ignored. A rules editor may tune rules; "
                   "it may not decide which workbook or which database the engine uses.",
                   icon=":material/gpp_maybe:")
    cols = st.columns(3)
    new_vals: dict[tuple, int] = {}
    for i, (label, path, lo, hi, step) in enumerate(PARAMS):
        new_vals[path] = cols[i % 3].number_input(label, lo, hi, _get(cfg.raw, path), step, key=f"p-{'.'.join(path)}")
    changed = {p: v for p, v in new_vals.items() if v != _get(cfg.raw, p)}
    draft_params: dict = {}
    for p, v in new_vals.items():
        _set(draft_params, p, int(v))
    if new_vals[("scoring", "bands", "Medium")] >= new_vals[("scoring", "bands", "High")]:
        st.error("Medium band must start below the High band.")
    p1, p2, p3 = st.columns(3)
    prev_p = p1.button("Preview impact", key="prev-params")
    save_p = p2.button("Save parameters and re-run", type="primary", key="save-params",
                       disabled=new_vals[("scoring", "bands", "Medium")] >= new_vals[("scoring", "bands", "High")])
    reset_p = p3.button("Reset to config.yaml defaults", key="reset-params")
    if prev_p:
        before, after, diff = _impact(r, draft_params, cfg.custom_rules)
        st.write(f"{len(changed)} value(s) changed. Leads: **{before} -> {after}**. Machines whose outcome changes: **{len(diff)}**")
        if len(diff):
            st.dataframe(diff, hide_index=True)
    if save_p:
        save_rules_file({**saved, "parameters": draft_params})
        ctx["reload"]()
        st.rerun()
    if reset_p:
        save_rules_file({k: v for k, v in saved.items() if k != "parameters"})
        ctx["reload"]()
        st.rerun()

    # ------------------------------------------------------------ 3. custom rules
    st.markdown("#### 3. Add your own rules (BR16 and up)")
    st.markdown("Each rule reads: **IF** *field* *operator* *value* **THEN** *SUPPRESS* (no outreach) or *REVIEW* "
                "(a person must check). Add rows with the **+** at the bottom of the table, delete with the checkbox on the left.")
    st.caption("Safety: a custom rule can only make the engine more cautious. It cannot create a lead, lift a "
               "suppression or override consent. A malformed saved rule is ignored, not fatal.")
    rules_df = pd.DataFrame(saved.get("custom_rules", []) or [], columns=list(EMPTY))
    rules_df["value"] = rules_df["value"].astype(str)
    rules_df["enabled"] = rules_df["enabled"].fillna(True).astype(bool)
    cfgcols = {
        "id": st.column_config.TextColumn("ID", help="BR16 or higher, unique", width="small"),
        "name": st.column_config.TextColumn("Name"),
        "field": st.column_config.SelectboxColumn("Field", options=list(FIELDS), required=True),
        "operator": st.column_config.SelectboxColumn("Operator", options=OPERATORS, required=True, width="small"),
        "value": st.column_config.TextColumn("Value", help="number, text, or true/false"),
        "action": st.column_config.SelectboxColumn("Then", options=ACTIONS, required=True, width="small"),
        "reason": st.column_config.TextColumn("Reason shown to dealer", width="large"),
        "enabled": st.column_config.CheckboxColumn("On", default=True, width="small"),
    }
    grid = st.data_editor(rules_df, num_rows="dynamic", hide_index=True, column_config=cfgcols,
                          key="custom_rules_grid")
    draft_rules = [{k: (None if pd.isna(v) else v) for k, v in row.items()} for row in grid.to_dict("records")]
    draft_rules = [{**x, "value": str(x["value"] if x["value"] is not None else ""), "enabled": bool(x.get("enabled", True))}
                   for x in draft_rules if any(x.get(k) not in (None, "") for k in ("id", "field", "reason"))]
    problems = validate(draft_rules)
    for p in problems:
        st.error(p)
    with st.expander("Examples"):
        st.markdown(
            "- `BR16` · asset.operating_hours `>=` 12000 · **REVIEW** · *Very high hours: confirm condition before outreach*\n"
            "- `BR17` · customer.industry `==` Mining · **REVIEW** · *Mining accounts are handled by the key-account team*\n"
            "- `BR18` · asset.model `contains` L200 · **SUPPRESS** · *Model under recall campaign; do not sell*")
    c1, c2 = st.columns(2)
    prev_r = c1.button("Preview impact", key="prev-rules", disabled=bool(problems))
    save_r = c2.button("Save rules and re-run", type="primary", key="save-rules", disabled=bool(problems))
    if prev_r:
        before, after, diff = _impact(r, {}, draft_rules)
        st.write(f"Leads: **{before} -> {after}**. Machines whose outcome changes: **{len(diff)}**")
        if len(diff):
            st.dataframe(diff, hide_index=True)
        else:
            st.caption("No machine changes outcome with these rules.")
    if save_r:
        save_rules_file({**saved, "custom_rules": draft_rules})
        ctx["reload"]()
        st.rerun()
    if cfg.custom_rules:
        st.caption(f"Active now: {', '.join(x['id'] for x in cfg.custom_rules)}. Their results appear in each lead's "
                   "'Rules checked' table and in the explanation, like any built-in rule.")
