"""Step 3: the ontology - a typed, machine-centred graph built from the Dataset.

Node types: Dealer, Customer, Consent, Machine, Warranty, ServiceContract, TelematicsEvent,
MeterReading, RepairOrder, Inspection, Quote, Engagement.
Edges carry the relationship name (OWNS, SERVICED_BY, COVERED_BY, ...).
Agents never read DataFrames directly: they ask the ontology for a machine's context.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import networkx as nx
import pandas as pd

from .ingest import Dataset


@dataclass
class MachineContext:
    asset: dict[str, Any]
    customer: dict[str, Any]
    dealer: dict[str, Any]
    consent: dict[str, Any]
    warranty: dict[str, Any]
    contract: dict[str, Any] | None
    telematics: list[dict[str, Any]] = field(default_factory=list)
    meter_readings: list[dict[str, Any]] = field(default_factory=list)
    repair_orders: list[dict[str, Any]] = field(default_factory=list)
    inspections: list[dict[str, Any]] = field(default_factory=list)
    quotes: list[dict[str, Any]] = field(default_factory=list)
    engagements: list[dict[str, Any]] = field(default_factory=list)

    @property
    def asset_id(self) -> str:
        return self.asset["asset_id"]


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return df.to_dict("records")


class Ontology:
    def __init__(self, ds: Dataset):
        self.ds = ds
        self.g = nx.MultiDiGraph()
        self._build()

    # --- construction -------------------------------------------------------------------
    def _add(self, node_id: str, node_type: str, data: dict[str, Any]) -> None:
        self.g.add_node(node_id, type=node_type, data=data)

    def _link(self, src: str, rel: str, dst: str) -> None:
        self.g.add_edge(src, dst, rel=rel)

    def _build(self) -> None:
        ds = self.ds
        for r in _records(ds.dealers):
            self._add(r["dealer_id"], "Dealer", r)
        for r in _records(ds.customers):
            self._add(r["customer_id"], "Customer", r)
            self._link(r["customer_id"], "SERVED_BY", r["dealer_id"])
        for r in _records(ds.consent):
            cid = f"CONSENT-{r['customer_id']}"
            self._add(cid, "Consent", r)
            self._link(r["customer_id"], "HAS", cid)
        for r in _records(ds.assets):
            self._add(r["asset_id"], "Machine", r)
            self._link(r["customer_id"], "OWNS", r["asset_id"])
            self._link(r["asset_id"], "SERVICED_BY", r["dealer_id"])
        for r in _records(ds.warranty):
            wid = f"WTY-{r['asset_id']}"
            self._add(wid, "Warranty", r)
            self._link(r["asset_id"], "COVERED_BY", wid)
        for r in _records(ds.contracts):
            self._add(r["contract_id"], "ServiceContract", r)
            self._link(r["asset_id"], "COVERED_BY", r["contract_id"])
        for df, key, ntype, rel in [
            (ds.telematics, "event_id", "TelematicsEvent", "RAISED"),
            (ds.meter_readings, "event_id", "MeterReading", "REPORTED"),
            (ds.repair_orders, "repair_order_id", "RepairOrder", "HAD_REPAIR"),
            (ds.inspections, "inspection_id", "Inspection", "HAD_INSPECTION"),
            (ds.quotes, "quote_id", "Quote", "HAS_QUOTE"),
            (ds.engagements, "engagement_id", "Engagement", "ABOUT"),
        ]:
            for r in _records(df):
                self._add(r[key], ntype, r)
                self._link(r["asset_id"], rel, r[key])

    # --- queries ---------------------------------------------------------------------------
    def node(self, node_id: str) -> dict[str, Any]:
        return self.g.nodes[node_id]["data"]

    def neighbours(self, node_id: str, rel: str) -> list[str]:
        return [v for _, v, d in self.g.out_edges(node_id, data=True) if d["rel"] == rel]

    def owner_of(self, asset_id: str) -> str:
        return next(u for u, _, d in self.g.in_edges(asset_id, data=True) if d["rel"] == "OWNS")

    def machine_ids(self) -> list[str]:
        return sorted(n for n, d in self.g.nodes(data=True) if d["type"] == "Machine")

    def machine_context(self, asset_id: str) -> MachineContext:
        """Everything about one machine, gathered by traversing named relationships."""
        cust_id = self.owner_of(asset_id)
        covers = self.neighbours(asset_id, "COVERED_BY")
        contract_ids = [c for c in covers if self.g.nodes[c]["type"] == "ServiceContract"]

        def linked(rel: str) -> list[dict[str, Any]]:
            return [self.node(n) for n in self.neighbours(asset_id, rel)]

        return MachineContext(
            asset=self.node(asset_id),
            customer=self.node(cust_id),
            dealer=self.node(self.neighbours(asset_id, "SERVICED_BY")[0]),
            consent=self._consent_of(cust_id),
            warranty=self.node(f"WTY-{asset_id}"),
            contract=self._primary_contract(contract_ids),
            telematics=linked("RAISED"),
            meter_readings=linked("REPORTED"),
            repair_orders=linked("HAD_REPAIR"),
            inspections=linked("HAD_INSPECTION"),
            quotes=linked("HAS_QUOTE"),
            engagements=linked("ABOUT"),
        )

    # A customer with no Contact Consent row is not permission to contact them. BR03 reads this
    # dict, and an unrecognised restriction fails closed to a review task; a missing row used to
    # raise IndexError and take the whole batch down with it.
    NO_CONSENT_RECORD = {"restriction": "UNKNOWN", "notes": "No contact-consent record on file",
                         "primary_contact": "", "email_ok": False, "phone_ok": False}

    def _consent_of(self, customer_id: str) -> dict[str, Any]:
        ids = self.neighbours(customer_id, "HAS")
        return self.node(ids[0]) if ids else {**self.NO_CONSENT_RECORD, "customer_id": customer_id}

    def _primary_contract(self, contract_ids: list[str]) -> dict[str, Any] | None:
        """The contract that governs this machine: the one running latest.

        A machine normally has history - last year's contract and this year's. Taking the first
        row let sheet order decide which contract BR10 and BR12 saw, so filing an old expired
        contract above the live one deleted the renewal lead altogether, and the mirror case
        re-offered a contract to a customer who already had one.
        """
        rows = [self.node(c) for c in contract_ids]
        if not rows:
            return None
        return max(rows, key=lambda r: (pd.notna(r["contract_end"]), r["contract_end"]))

    def customer_dealer(self, customer_id: str) -> str:
        return self.neighbours(customer_id, "SERVED_BY")[0]

    def stats(self) -> dict[str, int]:
        types = pd.Series([d["type"] for _, d in self.g.nodes(data=True)]).value_counts()
        return {"nodes": self.g.number_of_nodes(), "edges": self.g.number_of_edges(), **types.to_dict()}
