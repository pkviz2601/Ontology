"""User-defined machine-level rules (BR16 onward), added from the dashboard without touching code.

A custom rule is data:  IF <field> <operator> <value> THEN <SUPPRESS | REVIEW>.
It runs with the built-in machine gates (BR01-BR03). SUPPRESS stops outreach; REVIEW creates a
human review task (BR14 style). Custom rules can only make the engine MORE cautious: they cannot
create a lead, lift a suppression or override consent.
"""
from __future__ import annotations

from typing import Any

from .models import RuleResult
from .ontology import MachineContext

FIELDS: dict[str, str] = {
    "asset.operating_hours": "number", "asset.age_years": "number", "asset.model": "text",
    "asset.operational_status": "text", "asset.ownership_status": "text", "asset.dealer_id": "text",
    "customer.industry": "text", "customer.account_status": "text", "customer.dealer_id": "text",
    "consent.restriction": "text", "warranty.warranty_active": "bool",
}
OPERATORS = ["==", "!=", ">", ">=", "<", "<=", "contains"]
ACTIONS = ["SUPPRESS", "REVIEW"]
BUILTIN_IDS = {f"BR{i:02d}" for i in range(1, 16)}


def validate(rules: list[dict[str, Any]]) -> list[str]:
    """Return human-readable problems; an empty list means the rules are safe to save."""
    problems, seen = [], set()
    for i, r in enumerate(rules, start=1):
        rid = str(r.get("id", "")).strip()
        where = f"Row {i} ({rid or 'no id'})"
        if not rid:
            problems.append(f"Row {i}: id is required (for example BR16)")
        elif rid in BUILTIN_IDS:
            problems.append(f"{where}: {rid} is a built-in rule id; use BR16 or higher")
        elif rid in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(rid)
        if r.get("field") not in FIELDS:
            problems.append(f"{where}: field must be one of {', '.join(FIELDS)}")
            continue
        if r.get("operator") not in OPERATORS:
            problems.append(f"{where}: operator must be one of {', '.join(OPERATORS)}")
        if r.get("action") not in ACTIONS:
            problems.append(f"{where}: action must be SUPPRESS or REVIEW")
        kind = FIELDS[r["field"]]
        val = str(r.get("value", "")).strip()
        if val == "":
            problems.append(f"{where}: value is required")
        elif kind == "number":
            try:
                float(val)
            except ValueError:
                problems.append(f"{where}: {r['field']} is numeric; '{val}' is not a number")
            if r.get("operator") == "contains":
                problems.append(f"{where}: 'contains' only works on text fields")
        elif kind == "bool" and val.lower() not in ("true", "false"):
            problems.append(f"{where}: {r['field']} needs true or false")
        elif kind != "text" and r.get("operator") not in ("==", "!="):
            problems.append(f"{where}: {r['field']} supports only == and !=")
        if not str(r.get("reason", "")).strip():
            problems.append(f"{where}: reason is required (it is shown to the dealer)")
    return problems


def _lookup(ctx: MachineContext, field: str) -> Any:
    table, key = field.split(".", 1)
    row = {"asset": ctx.asset, "customer": ctx.customer, "consent": ctx.consent, "warranty": ctx.warranty}[table]
    return row.get(key)


def _matches(actual: Any, op: str, expected: str, kind: str) -> bool:
    if actual is None:
        return False
    if kind == "number":
        a, e = float(actual), float(expected)
        return {"==": a == e, "!=": a != e, ">": a > e, ">=": a >= e, "<": a < e, "<=": a <= e}.get(op, False)
    if kind == "bool":
        a, e = str(bool(actual)).lower(), expected.strip().lower()
        return (a == e) if op == "==" else (a != e)
    a, e = str(actual).lower(), expected.strip().lower()
    return {"==": a == e, "!=": a != e, "contains": e in a}.get(op, False)


def apply_custom_rules(ctx: MachineContext, rules: list[dict[str, Any]]) -> tuple[str | None, list[RuleResult]]:
    """Return (blocking outcome or None, results). Invalid rows are skipped, never crash the run."""
    outcome: str | None = None
    results: list[RuleResult] = []
    for r in rules:
        if validate([r]):  # a malformed row is skipped, never allowed to break the run
            continue
        field = r["field"]
        try:
            hit = _matches(_lookup(ctx, field), r["operator"], str(r["value"]), FIELDS[field])
        except (ValueError, TypeError):
            continue
        if hit:
            results.append(RuleResult(str(r["id"]), r["action"], str(r.get("reason", "")).strip()))
            # SUPPRESS outranks REVIEW whichever order the rows happen to be in. `outcome or`
            # could not overwrite an earlier REVIEW, so dragging a row in the rule editor
            # decided whether a machine was suppressed or merely flagged.
            if r["action"] == "SUPPRESS":
                outcome = "SUPPRESSED"
            elif r["action"] == "REVIEW" and outcome is None:
                outcome = "REVIEW"
        else:
            results.append(RuleResult(str(r["id"]), "PASS", f"{r.get('name') or r['id']}: not triggered"))
    return outcome, results
