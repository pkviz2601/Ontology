"""Step 4: turn a machine's context into signals and correlate them into clusters (BR04).

A signal keeps its source record ID so every lead can cite it (BR15).
Clusters group signals on the same machine and subsystem within a rolling 45-day window.
"""
from __future__ import annotations

import pandas as pd

from .config import Config
from .models import Cluster, Signal
from .ontology import MachineContext


def _text(value) -> str:
    """A spreadsheet cell as a string. A blank cell arrives as NaN, and NaN has no `.lower()`.

    Statuses are read back with `.lower()` and `.upper()` in scoring and in BR07/BR09, so one
    empty Outcome cell used to abort the run for all forty machines.
    """
    try:
        if value is None or pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)

# Quote statuses that end the commercial thread: won, or being drafted right now.
RESOLVED_QUOTE = ("ACCEPTED", "DRAFT")

ENGAGEMENT_KEYWORDS = [("cool", "Cooling"), ("renewal", "Contract"), ("contract", "Contract"),
                       ("maintenance", "General Service"), ("service", "General Service")]


def _engagement_subsystem(e: dict) -> str:
    text = f"{e.get('purpose', '')} {e.get('outcome', '')}".lower()
    for word, sub in ENGAGEMENT_KEYWORDS:
        if word in text:
            return sub
    return "General Service"


def build_signals(ctx: MachineContext, cfg: Config) -> list[Signal]:
    as_of = cfg.as_of
    a = ctx.asset
    sigs: list[Signal] = []

    # Telematics: collapse identical same-day events, keep every ID
    tel = pd.DataFrame(ctx.telematics)
    if not tel.empty:
        for (day, code), g in tel.groupby(["event_date", "event_code"]):
            # Same-day events with the same code are counted once, but they are not necessarily
            # identical. Taking row 0 meant the spreadsheet's row order decided the score - the
            # same two rows gave 83 or 91 depending on which was listed first - and an Active
            # alert could hide behind a Cleared one. The worst thing the machine reported that
            # day is what the day is worth, so take the strongest, preferring Active.
            first = g.assign(_active=g["event_status"].eq("Active")).sort_values(
                ["severity_rank", "_active"], ascending=False, kind="stable").iloc[0]
            sigs.append(Signal(
                signal_id=",".join(sorted(g["event_id"])), kind="TELEMATICS", asset_id=ctx.asset_id,
                subsystem=first["subsystem"], date=day, severity=int(first["severity_rank"]),
                status=_text(first["event_status"]),
                summary=f"{first['event_description']} ({first['measured_value']} {first['unit']}), "
                        f"{first['severity']}, {first['event_status']}",
                attrs={"occurrences": len(g), "severity_name": first["severity"]}))

    for r in ctx.repair_orders:
        if r["is_baseline"]:
            continue
        sigs.append(Signal(r["repair_order_id"], "REPAIR_ORDER", ctx.asset_id, r["subsystem"], r["open_date"],
                           f"{r['customer_complaint']}: {r['technician_finding']}"
                           + (f"; declined ({r['decline_reason']})" if r["work_state"] == "DECLINED" else "")
                           + (f" (estimate {cfg.money}{r['estimated_amount']:,.0f})" if pd.notna(r["estimated_amount"]) and r["estimated_amount"] else ""),
                           status=_text(r["work_state"]),
                           attrs={"estimate": r["estimated_amount"], "close_date": r["close_date"]}))

    for r in ctx.inspections:
        if r["is_baseline"] or not r["actionable"]:
            continue
        coverage_note = "coverage" in str(r["technician_recommendation"]).lower()
        sigs.append(Signal(r["inspection_id"], "INSPECTION", ctx.asset_id,
                           "Contract" if coverage_note else r["subsystem"], r["inspection_date"],
                           f"{r['observation']} ({r['measurement']}); {r['technician_recommendation']}",
                           status="COVERAGE_NOTE" if coverage_note else "FINDING",
                           attrs={"recommendation": r["technician_recommendation"]}))

    for q in ctx.quotes:
        last = max(q["created_date"], q["last_follow_up_date"])
        sigs.append(Signal(q["quote_id"], "QUOTE", ctx.asset_id, q["subsystem"], last,
                           f"{q['quote_type']} quote {cfg.money}{q['amount']:,.0f}, {q['status']}"
                           + (f" ({q['loss_reason']})" if pd.notna(q["loss_reason"]) else ""),
                           status=_text(q["status"]).upper(),
                           attrs={"amount": q["amount"], "loss_code": q["loss_code"],
                                  "days_since_followup": q["days_since_followup"],
                                  "is_valid": q["is_valid"], "last_follow_up": q["last_follow_up_date"]}))

    for e in ctx.engagements:
        sigs.append(Signal(e["engagement_id"], "ENGAGEMENT", ctx.asset_id, _engagement_subsystem(e),
                           e["engagement_date"], f"{e['channel']}: {e['purpose']} - {e['outcome']}",
                           status=_text(e["outcome"])))

    # State-based signal: maintenance due (BR09)
    date_due = a["next_service_due_date"] < as_of
    hours_due = a["hours_best"] >= a["next_service_due_hours"]
    if date_due or hours_due:
        meters = [m["reading_date"] for m in ctx.meter_readings]
        sigs.append(Signal(f"MAINT-{ctx.asset_id}", "MAINTENANCE_DUE", ctx.asset_id, "General Service",
                           max(meters) if (hours_due and meters) else a["next_service_due_date"],
                           f"Service due {a['next_service_due_date']:%d %b %Y} / {a['next_service_due_hours']:,} h; "
                           f"machine at {a['hours_best']:,} h",
                           attrs={"hours_due": bool(hours_due), "date_due": bool(date_due),
                                  "due_date": a["next_service_due_date"]}))

    # State-based signal: contract window (BR12) - renewal or recent expiry
    c = ctx.contract
    if c is not None:
        days_left = (c["contract_end"] - as_of).days
        if 0 <= days_left <= cfg.window("renewal"):
            sigs.append(Signal(c["contract_id"], "CONTRACT_WINDOW", ctx.asset_id, "Contract", as_of,
                               f"{c['contract_type']} ends {c['contract_end']:%d %b %Y} ({days_left} days)",
                               status="RENEWAL", attrs={"contract_end": c["contract_end"]}))
        elif -cfg.window("recent_expiry") <= days_left < 0:
            sigs.append(Signal(c["contract_id"], "CONTRACT_WINDOW", ctx.asset_id, "Contract", c["contract_end"],
                               f"{c['contract_type']} expired {c['contract_end']:%d %b %Y}",
                               status="RECENT_EXPIRY", attrs={"contract_end": c["contract_end"]}))
    return sigs


def _links_forward(group: list[Signal]) -> bool:
    """Should an older group be folded into the newest evidence on the same subsystem?

    Unfinished commercial history should: an Open, Declined or Expired quote is exactly the
    context BR06 and BR07 need when fresh evidence arrives on the same subsystem.

    Two statuses must NOT travel forward. An ACCEPTED quote is closed business, and a DRAFT older
    than the whole consolidation window is abandoned, not "being worked". Folding either one into
    today's evidence let a months-old quote decide the outcome of a brand-new Critical alert,
    because BR06 ("quote accepted" / "draft in progress") is checked before BR08 ever sees it.
    """
    if not all(s.kind in ("QUOTE", "ENGAGEMENT") for s in group):
        return False
    return not any(s.status in RESOLVED_QUOTE for s in group if s.kind == "QUOTE")


def correlate(signals: list[Signal], cfg: Config) -> list[Cluster]:
    """BR04: same machine + subsystem, rolling window. Older quotes link to newer evidence (BR06/BR07)."""
    window = cfg.window("consolidation")
    clusters: list[Cluster] = []
    by_sub: dict[str, list[Signal]] = {}
    for s in signals:
        if s.subsystem:
            by_sub.setdefault(s.subsystem, []).append(s)

    for sub, sigs in by_sub.items():
        sigs.sort(key=lambda s: s.date)
        groups: list[list[Signal]] = [[sigs[0]]]
        for s in sigs[1:]:
            if (s.date - groups[-1][-1].date).days <= window:
                groups[-1].append(s)
            else:
                groups.append([s])
        # Link still-open commercial history to the newest group on the same subsystem
        if len(groups) > 1:
            newest, kept, carried = groups[-1], [], []
            for gr in groups[:-1]:
                (carried if _links_forward(gr) else kept).append(gr)
            for gr in carried:
                newest[:0] = gr
            groups = kept + [newest]
        clusters += [Cluster(signals[0].asset_id, sub, gr) for gr in groups]
    return clusters
