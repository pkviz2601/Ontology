"""Step 7b-8: persist decisions, human approvals, outcomes and review tasks in SQLite."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .models import Decision

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
  opportunity_id TEXT PRIMARY KEY, asset_id TEXT, subsystem TEXT, outcome TEXT, dealer_id TEXT,
  offer_id TEXT, score INTEGER, band TEXT, urgent INTEGER, as_of TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  opportunity_id TEXT PRIMARY KEY, approver TEXT, approver_role TEXT, decision TEXT,
  offer_id TEXT, reason TEXT, channel TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS outcomes (
  opportunity_id TEXT PRIMARY KEY, disposition TEXT, reason TEXT, value REAL,
  signal_ids TEXT, recorded_by TEXT, recorded_at TEXT);
CREATE TABLE IF NOT EXISTS llm_usage (
  ts TEXT, feature TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER,
  latency_ms INTEGER, ok INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS llm_eval (ts TEXT, kind TEXT, payload TEXT);
"""


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(path), check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)

    def save_decisions(self, decisions: list[Decision], as_of: str) -> None:
        rows = [(d.opportunity_id, d.asset_id, d.subsystem, d.outcome, d.dealer_id, d.offer_id, d.score,
                 d.band, int(d.urgent), as_of, json.dumps(d.to_dict(), default=str)) for d in decisions]
        self.con.executemany("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.con.commit()

    def approve(self, opportunity_id: str, approver: str, approver_role: str, decision: str,
                reason: str = "", offer_id: str = "", channel: str = "dashboard") -> dict:
        if decision not in ("APPROVED", "REJECTED"):
            raise ValueError("decision must be APPROVED or REJECTED")
        if decision == "REJECTED" and not reason:
            raise ValueError("a reason is required when rejecting")
        row = self.con.execute("SELECT outcome FROM decisions WHERE opportunity_id=?", (opportunity_id,)).fetchone()
        if not row or row["outcome"] != "LEAD":
            raise ValueError(f"{opportunity_id} is not an open lead")
        self.con.execute("INSERT OR REPLACE INTO approvals VALUES (?,?,?,?,?,?,?,?)",
                         (opportunity_id, approver, approver_role, decision, offer_id, reason, channel,
                          datetime.now().isoformat(timespec="seconds")))
        self.con.commit()
        return {"opportunity_id": opportunity_id, "decision": decision}

    def record_outcome(self, opportunity_id: str, disposition: str, reason: str = "",
                       value: float = 0.0, recorded_by: str = "") -> dict:
        if disposition not in ("WON", "LOST", "DEFERRED"):
            raise ValueError("disposition must be WON, LOST or DEFERRED")
        appr = self.con.execute("SELECT decision FROM approvals WHERE opportunity_id=?", (opportunity_id,)).fetchone()
        if not appr or appr["decision"] != "APPROVED":
            raise ValueError("an outcome can only be recorded for an approved lead")
        payload = json.loads(self.con.execute("SELECT payload FROM decisions WHERE opportunity_id=?",
                                              (opportunity_id,)).fetchone()["payload"])
        self.con.execute("INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?,?,?,?)",
                         (opportunity_id, disposition, reason, value, ",".join(payload["signal_ids"]),
                          recorded_by, datetime.now().isoformat(timespec="seconds")))
        self.con.commit()
        return {"opportunity_id": opportunity_id, "disposition": disposition, "linked_signals": payload["signal_ids"]}

    def log_usage(self, row: dict) -> None:
        self.con.execute("INSERT INTO llm_usage VALUES (?,?,?,?,?,?,?,?)",
                         (row["ts"], row["feature"], row["model"], row["prompt_tokens"], row["completion_tokens"],
                          row["latency_ms"], row["ok"], row.get("error", "")))
        self.con.commit()

    def save_eval(self, kind: str, payload: dict) -> None:
        self.con.execute("INSERT INTO llm_eval VALUES (?,?,?)",
                         (datetime.now().isoformat(timespec="seconds"), kind, json.dumps(payload, default=str)))
        self.con.commit()

    def last_evals(self, kind: str, limit: int = 5) -> list[dict]:
        rows = self.con.execute("SELECT ts, payload FROM llm_eval WHERE kind=? ORDER BY ts DESC LIMIT ?", (kind, limit)).fetchall()
        return [{"ts": r["ts"], **json.loads(r["payload"])} for r in rows]

    def table(self, name: str) -> list[dict]:
        return [dict(r) for r in self.con.execute(f"SELECT * FROM {name}")]  # noqa: S608 (fixed names)
