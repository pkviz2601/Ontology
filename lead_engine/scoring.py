"""Step 6: transparent 0-100 priority score (five factors) and priority band."""
from __future__ import annotations

from .config import Config
from .models import Cluster

def score_cluster(c: Cluster, cfg: Config, max_quote: float, urgent_hint: bool) -> tuple[int, dict[str, int], str]:
    s = cfg.scoring
    tel = [x for x in c.of_kind("TELEMATICS") if x.status == "Active"]
    names = {4: "Critical", 3: "High", 2: "Medium", 1: "Low"}
    if tel:
        sev = s["severity"].get(names.get(max(x.severity for x in tel), "Low"), 0)
    elif c.of_kind("INSPECTION"):
        sev = s["inspection_severity"]
    else:
        sev = s["base_severity"]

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
        amounts = [q.attrs.get("amount", 0) for q in c.of_kind("QUOTE")]
        amounts += [r.attrs.get("estimate", 0) or 0 for r in c.of_kind("REPAIR_ORDER")]
        val = round(max(amounts, default=0) / max_quote * s["value_max"]) if max_quote else 0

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
    return total, breakdown, band
