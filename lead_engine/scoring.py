"""Step 6: transparent 0-100 priority score (five factors) and priority band.

The score and the `urgent` flag are decided together and returned together, so the badge a user
sees and the urgency points in the breakdown can never disagree.
"""
from __future__ import annotations

import math

from .config import Config
from .models import Cluster


def _money(value) -> float:
    """A missing, blank or NaN amount is worth nothing.

    `value or 0` does not catch NaN - NaN is truthy, survives into max() and makes round() raise.
    """
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) and v > 0 else 0.0


def score_cluster(c: Cluster, cfg: Config, max_quote: float,
                  urgent_hint: bool) -> tuple[int, dict[str, int], str, bool]:
    s = cfg.scoring
    tel = [x for x in c.of_kind("TELEMATICS") if x.status == "Active"]
    names = {4: "Critical", 3: "High", 2: "Medium", 1: "Low"}
    # Strongest evidence wins. Taking the telematics score whenever ANY alert is present meant a
    # Low alert landing on an inspection finding LOWERED the severity score (12 -> 4).
    candidates = [s["base_severity"]]
    if tel:
        candidates.append(s["severity"].get(names.get(max(x.severity for x in tel), ""), 0))
    if c.of_kind("INSPECTION"):
        candidates.append(s["inspection_severity"])
    sev = max(candidates)

    kinds = {k for k in ("TELEMATICS", "REPAIR_ORDER", "INSPECTION", "QUOTE") if c.of_kind(k)}
    cs = s["corroboration"]
    cor = cs["one"] if len(kinds) <= 1 else cs["two"] if len(kinds) == 2 else cs["three_plus"]
    if any(e.status.lower() != "no response" for e in c.of_kind("ENGAGEMENT")):
        cor += cs["engagement_bonus"]
    if len({x.date for x in tel if x.severity >= 2}) >= 2:
        cor += cs["repeat_bonus"]
    cor = min(cor, cs["three_plus"])

    if c.of_kind("MAINTENANCE_DUE", "CONTRACT_WINDOW"):
        val = s["fixed_value"]
    else:
        amounts = [_money(q.attrs.get("amount")) for q in c.of_kind("QUOTE")]
        amounts += [_money(r.attrs.get("estimate")) for r in c.of_kind("REPAIR_ORDER")]
        biggest, ceiling = max(amounts, default=0.0), _money(max_quote)
        # Capped at the factor's own maximum. The ceiling is the largest QUOTE in the book, but
        # `amounts` also holds repair estimates, which were never part of that ceiling: one
        # estimate above the biggest quote scored 103 out of 20 and took the total to 175/100,
        # permanently pinning that lead to rank 1.
        val = min(round(biggest / ceiling * s["value_max"]), s["value_max"]) if ceiling and biggest else 0

    recommendations = " ".join(str(x.attrs.get("recommendation", "")) for x in c.of_kind("INSPECTION")).lower()
    maint = c.of_kind("MAINTENANCE_DUE")
    urgent = (urgent_hint or "before" in recommendations or "immediately" in recommendations
              or any(m.attrs["hours_due"] for m in maint)
              or any(w.status == "RENEWAL" for w in c.of_kind("CONTRACT_WINDOW")))
    urg = s["urgency"] if urgent else 0

    newest = max(x.date for x in c.signals if x.kind != "ENGAGEMENT")
    age = (cfg.as_of - newest).days
    rs = s["recency"]
    rec = rs["within_7"] if age <= 7 else rs["within_30"] if age <= 30 else rs["older"]

    breakdown = {"severity": sev, "corroboration": cor, "value": val, "urgency": urg, "recency": rec}
    total = sum(breakdown.values())
    bands = s["bands"]
    band = "High" if total >= bands["High"] else "Medium" if total >= bands["Medium"] else "Low"
    return total, breakdown, band, urgent
