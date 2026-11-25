"""Plain data classes shared by every module (the ontology's runtime objects)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import pandas as pd

# Outcomes a machine or cluster can end in, in priority order (first wins for a machine)
OUTCOME_PRIORITY = [
    "REVIEW",            # BR01/BR02/BR14: a person must resolve something first
    "WARRANTY_REVIEW",   # BR13
    "LEAD",              # commercial lead, pending human approval
    "ATTACH_TO_REPAIR",  # BR05
    "BEING_WORKED",      # BR06: quote already being worked / draft
    "WON",               # quote already accepted
    "DEFERRED",          # BR07 (under 30 days) / BR09 (callback requested)
    "SUPPRESSED",        # BR01 storage / BR03 Do Not Contact
    "NO_LEAD",           # weak, resolved or no qualifying evidence
]


@dataclass
class Signal:
    """One piece of evidence about a machine (a source record or a derived state)."""
    signal_id: str              # source record ID, kept for citation (BR15)
    kind: str                   # TELEMATICS | REPAIR_ORDER | INSPECTION | QUOTE | ENGAGEMENT | MAINTENANCE_DUE | CONTRACT_WINDOW
    asset_id: str
    subsystem: str
    date: pd.Timestamp
    summary: str
    severity: int = 0           # 0 Info .. 4 Critical (telematics only)
    status: str = ""
    attrs: dict[str, Any] = field(default_factory=dict)

    def cite(self) -> str:
        return f"{self.signal_id} ({self.date:%d %b %Y})"


@dataclass
class RuleResult:
    rule_id: str
    result: str                 # PASS | SUPPRESS | REVIEW | DEFER | INFO | FAIL
    reason: str
    record_ids: list[str] = field(default_factory=list)


@dataclass
class Cluster:
    asset_id: str
    subsystem: str
    signals: list[Signal]

    def of_kind(self, *kinds: str) -> list[Signal]:
        return [s for s in self.signals if s.kind in kinds]

    @property
    def ids(self) -> list[str]:
        return [s.signal_id for s in self.signals]

    @property
    def latest(self) -> pd.Timestamp:
        return max(s.date for s in self.signals)


@dataclass
class Decision:
    """The result for one cluster (an opportunity if outcome == LEAD)."""
    asset_id: str
    subsystem: str
    outcome: str
    customer_id: str = ""
    customer_name: str = ""
    dealer_id: str = ""
    dealer_name: str = ""
    offer_id: str = ""
    offer_note: str = ""
    secondary_offers: list[str] = field(default_factory=list)
    signal_ids: list[str] = field(default_factory=list)
    rule_results: list[RuleResult] = field(default_factory=list)
    score: int = 0
    score_breakdown: dict[str, int] = field(default_factory=dict)
    band: str = ""
    urgent: bool = False
    approvals_required: list[str] = field(default_factory=list)
    explanation: str = ""
    reason: str = ""
    # Which cluster this is on that subsystem. BR04 deliberately splits evidence more than the
    # consolidation window apart into separate clusters, and each one becomes its own Decision,
    # so asset + subsystem alone is not a unique name. The store keys on opportunity_id, so two
    # clusters sharing an ID meant one was silently overwritten and could never be approved.
    seq: int = 0

    @property
    def opportunity_id(self) -> str:
        base = f"OPP-{self.asset_id}-{self.subsystem.replace(' ', '')}"
        return base if not self.seq else f"{base}-{self.seq + 1}"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["opportunity_id"] = self.opportunity_id
        d["rules_checked"] = ", ".join(sorted({r.rule_id for r in self.rule_results}))
        return d


@dataclass
class MachineResult:
    asset_id: str
    outcome: str
    decisions: list[Decision]
    machine_rules: list[RuleResult]

    @property
    def leads(self) -> list[Decision]:
        return [d for d in self.decisions if d.outcome == "LEAD"]
