"""Step 7b-8: persist decisions, human approvals, outcomes and review tasks in SQLite.

Approvals and outcomes are APPEND-ONLY: every decision is kept, and the most recent row for an
opportunity is the current one. `table()` returns that current view (what the dashboards want);
`history()` returns the full trail (what an audit wants).

Business rules that guard a write live HERE, not only in the UI or the MCP tool, so that every
caller - dashboard, MCP tool server, LangGraph workflow, voice agent, a direct call - is covered.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .models import Decision

ACCOUNT_MANAGER = "account manager"
DECISIONS = ("APPROVED", "REJECTED")
DISPOSITIONS = ("WON", "LOST", "DEFERRED")

# Append-only tables carry a surrogate key; opportunity_id is indexed but NOT unique.
APPROVALS_DDL = """CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, opportunity_id TEXT NOT NULL, approver TEXT, approver_role TEXT,
  decision TEXT, offer_id TEXT, reason TEXT, channel TEXT, decided_at TEXT)"""
APPROVALS_COLS = ("opportunity_id", "approver", "approver_role", "decision",
                  "offer_id", "reason", "channel", "decided_at")

OUTCOMES_DDL = """CREATE TABLE IF NOT EXISTS outcomes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, opportunity_id TEXT NOT NULL, disposition TEXT, reason TEXT,
  value REAL, signal_ids TEXT, recorded_by TEXT, recorded_at TEXT)"""
OUTCOMES_COLS = ("opportunity_id", "disposition", "reason", "value",
                 "signal_ids", "recorded_by", "recorded_at")

APPEND_ONLY = {"approvals": (APPROVALS_DDL, APPROVALS_COLS), "outcomes": (OUTCOMES_DDL, OUTCOMES_COLS)}

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS decisions (
  opportunity_id TEXT PRIMARY KEY, asset_id TEXT, subsystem TEXT, outcome TEXT, dealer_id TEXT,
  offer_id TEXT, score INTEGER, band TEXT, urgent INTEGER, as_of TEXT, payload TEXT);
{APPROVALS_DDL};
CREATE INDEX IF NOT EXISTS ix_approvals_opp ON approvals (opportunity_id, id);
{OUTCOMES_DDL};
CREATE INDEX IF NOT EXISTS ix_outcomes_opp ON outcomes (opportunity_id, id);
CREATE TABLE IF NOT EXISTS llm_usage (
  ts TEXT, feature TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER,
  latency_ms INTEGER, ok INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS llm_eval (ts TEXT, kind TEXT, payload TEXT);
"""


def _norm_role(role: str | None) -> str:
    """Case- and whitespace-insensitive role name, so 'Account Manager ' == 'account manager'."""
    return " ".join(str(role or "").split()).lower()


def _norm_token(value: str | None) -> str:
    """Normalise a caller-supplied enum token (decision, disposition, channel)."""
    return str(value or "").strip().upper()


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(path), check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self._migrate_append_only()
        self.con.executescript(SCHEMA)

    # ------------------------------------------------------------------ schema
    def _migrate_append_only(self) -> None:
        """Rebuild a pre-existing single-row-per-opportunity table as append-only, keeping its rows."""
        for name, (ddl, cols) in APPEND_ONLY.items():
            existing = [r["name"] for r in self.con.execute(f"PRAGMA table_info({name})")]  # noqa: S608 (fixed names)
            if not existing or "id" in existing:
                continue  # table absent (created fresh) or already migrated
            shared = [c for c in cols if c in existing]
            self.con.execute(f"ALTER TABLE {name} RENAME TO {name}_legacy")  # noqa: S608
            self.con.execute(ddl)
            if shared:
                joined = ", ".join(shared)
                self.con.execute(  # noqa: S608 (column names come from our own constants)
                    f"INSERT INTO {name} ({joined}) SELECT {joined} FROM {name}_legacy ORDER BY rowid")
            self.con.execute(f"DROP TABLE {name}_legacy")  # noqa: S608
            self.con.commit()

    # ------------------------------------------------------------------ writes
    def save_decisions(self, decisions: list[Decision], as_of: str) -> None:
        rows = [(d.opportunity_id, d.asset_id, d.subsystem, d.outcome, d.dealer_id, d.offer_id, d.score,
                 d.band, int(d.urgent), as_of, json.dumps(d.to_dict(), default=str)) for d in decisions]
        self.con.executemany("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        self.con.commit()

    def approve(self, opportunity_id: str, approver: str, approver_role: str, decision: str,
                reason: str = "", offer_id: str = "", channel: str = "dashboard") -> dict:
        """Record an approval or rejection. Enforces BR03 for every caller.

        The decision token is normalised BEFORE it is used in any gate, so that a differently-cased
        spelling cannot take a different path through the checks.
        """
        decision = _norm_token(decision)
        if decision not in DECISIONS:
            raise ValueError("decision must be APPROVED or REJECTED")
        if decision == "REJECTED" and not reason:
            raise ValueError("a reason is required when rejecting")
        row = self.con.execute("SELECT outcome, payload FROM decisions WHERE opportunity_id=?",
                               (opportunity_id,)).fetchone()
        if not row or row["outcome"] != "LEAD":
            raise ValueError(f"{opportunity_id} is not an open lead")

        # BR03: an Account-Manager-Only customer can only be APPROVED by the account manager.
        # Enforced in the store so the UI, the MCP tool, the workflow and the voice agent are all covered.
        try:
            required = json.loads(row["payload"]).get("approvals_required") or []
        except (TypeError, ValueError, json.JSONDecodeError):
            required = []
        if decision == "APPROVED" and any(_norm_role(r) == ACCOUNT_MANAGER for r in required) \
                and _norm_role(approver_role) != ACCOUNT_MANAGER:
            raise ValueError("Account Manager Only customer: account-manager approval required (BR03)")

        self.con.execute(
            f"INSERT INTO approvals ({', '.join(APPROVALS_COLS)}) VALUES (?,?,?,?,?,?,?,?)",
            (opportunity_id, approver, approver_role, decision, offer_id, reason, channel,
             datetime.now().isoformat(timespec="seconds")))
        self.con.commit()
        return {"opportunity_id": opportunity_id, "decision": decision}

    def record_outcome(self, opportunity_id: str, disposition: str, reason: str = "",
                       value: float = 0.0, recorded_by: str = "") -> dict:
        disposition = _norm_token(disposition)
        if disposition not in DISPOSITIONS:
            raise ValueError("disposition must be WON, LOST or DEFERRED")
        appr = self.current_approval(opportunity_id)
        if not appr or appr["decision"] != "APPROVED":
            raise ValueError("an outcome can only be recorded for an approved lead")
        payload = json.loads(self.con.execute("SELECT payload FROM decisions WHERE opportunity_id=?",
                                              (opportunity_id,)).fetchone()["payload"])
        self.con.execute(
            f"INSERT INTO outcomes ({', '.join(OUTCOMES_COLS)}) VALUES (?,?,?,?,?,?,?)",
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

    # ------------------------------------------------------------------ reads
    def last_evals(self, kind: str, limit: int = 5) -> list[dict]:
        rows = self.con.execute("SELECT ts, payload FROM llm_eval WHERE kind=? ORDER BY ts DESC LIMIT ?", (kind, limit)).fetchall()
        return [{"ts": r["ts"], **json.loads(r["payload"])} for r in rows]

    def current_approval(self, opportunity_id: str) -> dict | None:
        """The approval in force right now: the most recent row for this opportunity."""
        row = self.con.execute(
            "SELECT * FROM approvals WHERE opportunity_id=? ORDER BY id DESC LIMIT 1", (opportunity_id,)).fetchone()
        return dict(row) if row else None

    def table(self, name: str) -> list[dict]:
        """Current state: one row per opportunity for the append-only tables, all rows otherwise."""
        if name in APPEND_ONLY:
            return [dict(r) for r in self.con.execute(  # noqa: S608 (fixed names)
                f"SELECT * FROM {name} WHERE id IN "
                f"(SELECT MAX(id) FROM {name} GROUP BY opportunity_id) ORDER BY id")]
        return [dict(r) for r in self.con.execute(f"SELECT * FROM {name}")]  # noqa: S608 (fixed names)

    def history(self, name: str, opportunity_id: str | None = None) -> list[dict]:
        """The full append-only trail, oldest first - every decision ever recorded."""
        if name not in APPEND_ONLY:
            return self.table(name)
        if opportunity_id:
            return [dict(r) for r in self.con.execute(  # noqa: S608 (fixed names)
                f"SELECT * FROM {name} WHERE opportunity_id=? ORDER BY id", (opportunity_id,))]
        return [dict(r) for r in self.con.execute(f"SELECT * FROM {name} ORDER BY id")]  # noqa: S608
