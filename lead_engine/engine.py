"""The pipeline: evaluate every machine and return decisions (pure Python, no LLM required).

load -> ontology -> signals -> correlate -> gates -> cluster rules -> score -> offer -> explain
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .config import Config, load_config
from .custom_rules import apply_custom_rules
from .ingest import Dataset, load_dataset
from .models import OUTCOME_PRIORITY, Decision, MachineResult, Signal
from .ontology import Ontology
from .rules import contract_eligible, decide_cluster, machine_gates
from .scoring import score_cluster
from .explain import explain
from .signals import build_signals, correlate


@dataclass
class EngineRun:
    cfg: Config
    ds: Dataset
    ontology: Ontology
    results: dict[str, MachineResult]
    # Simulated evidence, by machine. Kept on the run so a live demo can be replayed: hand the
    # same dict to the next run() and the injected alerts are still there after a data refresh.
    injected: dict[str, list[Signal]] = field(default_factory=dict)

    @property
    def decisions(self) -> list[Decision]:
        return [d for r in self.results.values() for d in r.decisions]

    @property
    def leads(self) -> list[Decision]:
        return sorted([d for d in self.decisions if d.outcome == "LEAD"],
                      key=lambda d: (not d.urgent, -d.score, -d.score_breakdown.get("severity", 0), d.asset_id))

    def lead_table(self) -> pd.DataFrame:
        rows = [{"rank": i + 1, "opportunity_id": d.opportunity_id, "asset_id": d.asset_id,
                 "subsystem": d.subsystem, "customer": f"{d.customer_id} {d.customer_name}",
                 "dealer": f"{d.dealer_id} {d.dealer_name}", "offer": d.offer_id,
                 "secondary": ", ".join(d.secondary_offers), "score": d.score, "band": d.band,
                 "urgent": d.urgent, "evidence": ", ".join(d.signal_ids),
                 "approval": " + ".join(d.approvals_required)} for i, d in enumerate(self.leads)]
        return pd.DataFrame(rows)

    def machine_table(self) -> pd.DataFrame:
        rows = []
        for aid, r in sorted(self.results.items()):
            main = next((d for d in r.decisions if d.outcome == r.outcome), None)
            rows.append({"asset_id": aid, "outcome": r.outcome,
                         "reason": main.reason if main else "; ".join(x.reason for x in r.machine_rules
                                                                    if x.result not in ("PASS", "INFO")),
                         "offer": main.offer_id if main else "",
                         "evidence": ", ".join(main.signal_ids) if main else "",
                         "rules": ", ".join(sorted({x.rule_id for x in (main.rule_results if main else r.machine_rules)}))})
        return pd.DataFrame(rows)


def evaluate_machine(asset_id: str, ont: Ontology, cfg: Config, extra_signals=None) -> MachineResult:
    ds = ont.ds
    ctx = ont.machine_context(asset_id)
    offers = ds.offers.set_index("offer_id").to_dict("index")
    max_quote = float(ds.quotes["amount"].max())

    sigs = build_signals(ctx, cfg) + list(extra_signals or [])
    clusters = correlate(sigs, cfg)
    gate, machine_rr = machine_gates(ctx, ont.customer_dealer(ctx.customer["customer_id"]))
    custom_gate, custom_rr = apply_custom_rules(ctx, cfg.custom_rules)  # BR16+ added from the dashboard
    gate, machine_rr = gate or custom_gate, machine_rr + custom_rr

    base = dict(customer_id=ctx.customer["customer_id"], customer_name=ctx.customer["customer_name"],
                dealer_id=ctx.dealer["dealer_id"], dealer_name=ctx.dealer["dealer_name"])

    if gate:  # SUPPRESSED or REVIEW at machine level stops all outreach
        d = Decision(asset_id=asset_id, subsystem="(machine)", outcome=gate,
                     signal_ids=[i for c in clusters for i in c.ids], rule_results=machine_rr,
                     reason="; ".join(r.reason for r in machine_rr if r.result in ("SUPPRESS", "REVIEW")), **base)
        return MachineResult(asset_id, gate, [d], machine_rr)

    approvals = ["Dealer service sales lead"]
    if ctx.consent["restriction"] == "ACCOUNT_MANAGER_ONLY":
        approvals.append("Account manager")

    decisions: list[Decision] = []
    secondary: list[str] = []
    nth: dict[str, int] = {}   # clusters seen so far on each subsystem, to keep opportunity IDs unique
    for c in clusters:
        res = decide_cluster(c, ctx, cfg, clusters)
        if res["offer_note"].startswith("SECONDARY:"):
            secondary.append(res["offer_note"].split(":", 1)[1])
        seq = nth.get(c.subsystem, 0)
        nth[c.subsystem] = seq + 1
        d = Decision(asset_id=asset_id, subsystem=c.subsystem, outcome=res["outcome"],
                     offer_id=res["offer_id"], offer_note=res["offer_note"], signal_ids=c.ids,
                     rule_results=machine_rr + res["rule_results"], reason=res["reason"],
                     urgent=res["urgent"], seq=seq, **base)
        if d.outcome == "LEAD":
            # Scoring owns the final urgency verdict: it sees the inspection wording, the overdue
            # service hours and the contract window that the cluster rules do not look at. Taking
            # the flag from the same place as the urgency points keeps badge and breakdown honest.
            d.score, d.score_breakdown, d.band, d.urgent = score_cluster(c, cfg, max_quote, res["urgent"])
            d.approvals_required = list(approvals)  # copy: one list per Decision, never shared
        decisions.append((d, c))

    # Secondary offers: maintenance by date, contract after repair (BR10 + BR11)
    ok, _ = contract_eligible(ctx, cfg)
    has_contract_lead = any(d.outcome == "LEAD" and d.subsystem == "Contract" for d, _ in decisions)
    for d, c in decisions:
        if d.outcome != "LEAD" or d.subsystem == "General Service":
            continue
        d.secondary_offers = list(secondary)
        if ok and not has_contract_lead and d.offer_id == "OFF01":
            d.secondary_offers.append("OFF03 after repair (BR11: known condition not covered)")
        d.explanation = explain(d, c, ctx, cfg, offers)
    for d, c in decisions:
        if d.outcome == "LEAD" and not d.explanation:
            d.explanation = explain(d, c, ctx, cfg, offers)

    final = [d for d, _ in decisions]
    if not final:
        final = [Decision(asset_id=asset_id, subsystem="(machine)", outcome="NO_LEAD",
                          reason="No qualifying evidence", rule_results=machine_rr, **base)]
    outcome = next(o for o in OUTCOME_PRIORITY if any(d.outcome == o for d in final))
    return MachineResult(asset_id, outcome, final, machine_rr)


def run(cfg: Config | None = None, injected: dict[str, list[Signal]] | None = None) -> EngineRun:
    """Evaluate every machine.

    `injected` carries simulated evidence from a previous run (see `fast_lane`). Passing it back
    in is what makes a live demo survive a data refresh: the engine is still a pure function of
    (workbook, config, injected evidence), and nothing is hidden in process state.
    """
    cfg = cfg or load_config()
    ds = load_dataset(cfg)
    ont = Ontology(ds)
    injected = {k: list(v) for k, v in (injected or {}).items() if v}
    results = {aid: evaluate_machine(aid, ont, cfg, extra_signals=injected.get(aid))
               for aid in ont.machine_ids()}
    return EngineRun(cfg, ds, ont, results, injected)


SEVERITY_LEVELS = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}


def simulated_alert(asset_id: str, subsystem: str, description: str, when: pd.Timestamp,
                    severity: str = "Critical", seq: int = 0) -> Signal:
    """One simulated telematics event, clearly marked as such in its ID and its summary."""
    rank = SEVERITY_LEVELS.get(severity, 4)
    return Signal(signal_id=f"SIM-{asset_id}-{subsystem[:3].upper()}{seq + 1:02d}", kind="TELEMATICS",
                  asset_id=asset_id, subsystem=subsystem, date=when, severity=rank, status="Active",
                  summary=f"{description}, {severity}, Active (simulated)",
                  attrs={"severity_name": severity, "simulated": True})


def fast_lane(run_: EngineRun, asset_id: str, subsystem: str, description: str,
              when: str | None = None, severity: str = "Critical") -> MachineResult:
    """Fast lane: add one simulated active event and re-evaluate only that machine.

    The event is remembered on the run, so a second injection builds on the first instead of
    replacing it, and a later full re-run can reproduce exactly what is on screen.
    """
    ts = pd.Timestamp(when) if when else run_.cfg.as_of
    history = run_.injected.setdefault(asset_id, [])
    history.append(simulated_alert(asset_id, subsystem, description, ts, severity, len(history)))
    result = evaluate_machine(asset_id, run_.ontology, run_.cfg, extra_signals=history)
    run_.results[asset_id] = result
    return result
