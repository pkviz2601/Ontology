"""Step 7a: BR15 explanation - cite records and dates, why they belong together,
rules checked, recommended action and the approval needed."""
from __future__ import annotations

from .config import Config
from .llm import polish
from .models import Cluster, Decision
from .ontology import MachineContext


def explain(d: Decision, c: Cluster, ctx: MachineContext, cfg: Config, offers: dict[str, dict]) -> str:
    a = ctx.asset
    lines = [
        f"Lead {d.opportunity_id} - priority {d.band} ({d.score}){' - URGENT' if d.urgent else ''}",
        f"Machine: {a['asset_id']} {a['model']}, owned by {ctx.customer['customer_id']} "
        f"{ctx.customer['customer_name']}; {a['operational_status']}, {a['ownership_status']}; "
        f"{a['hours_best']:,} hours; installed {a['install_date']:%d %b %Y}.",
        f"Why: {d.reason}.",
        "Evidence:",
    ]
    for s in sorted(c.signals, key=lambda x: x.date):
        lines.append(f"  - {s.cite()}: {s.summary}")
    lines.append(f"Why they belong together (BR04): same machine and subsystem ({c.subsystem}); "
                 f"records linked within the {cfg.window('consolidation')}-day rolling window "
                 f"or as earlier quotes re-engaged under BR06/BR07.")
    lines.append("Rules checked: " + "; ".join(f"{r.rule_id} {r.result.lower()} - {r.reason}"
                                              for r in d.rule_results))
    off = offers.get(d.offer_id, {})
    lines.append(f"Recommended action: {d.offer_id} {off.get('offer_name', '')} - {d.offer_note}.")
    if d.secondary_offers:
        lines.append("Also consider: " + ", ".join(d.secondary_offers) + ".")
    if off.get("important_limitation"):
        lines.append(f"Limitation to state: {off['important_limitation']}.")
    lines.append(f"Approval needed: {' + '.join(d.approvals_required)} at {d.dealer_id} {d.dealer_name} "
                 f"before any customer contact.")
    return polish("\n".join(lines), cfg)  # GPT-4o rewrite only if llm.polish_on_run is true
