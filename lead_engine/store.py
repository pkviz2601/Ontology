"""Step 7b-8: persist decisions, human approvals, outcomes and review tasks in SQLite.

Three properties this module is responsible for, because it is the one place every caller passes
through (dashboard, MCP tool server, LangGraph workflow, voice agent, a direct call):

1. Business rules that guard a write are enforced HERE, not only in the UI or in a tool. BR03 lived
   in the UI and in the MCP tool, and the workflow had no check at all.
2. Approvals and outcomes are APPEND-ONLY. Every decision is kept; the most recent row for an
   opportunity is the current one. `table()` gives that current view (what the dashboards want),
   `history()` gives the full trail (what an audit wants).
3. A validation and the write it guards happen in ONE transaction, so a concurrent writer cannot
   slip between them.

Connections are per-thread. Streamlit serves each session on its own thread and sqlite3 connections
are not safe to share across threads; one shared connection also means one thread's commit() commits
another thread's half-finished work.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .models import Decision
from .principal import ACCOUNT_MANAGER, normalise_role

DECISIONS = ("APPROVED", "REJECTED")
DISPOSITIONS = ("WON", "LOST", "DEFERRED")
MIN_REASON = 5  # characters, after trimming: "l" or "   " is not a reason anyone can review

# Append-only tables carry a surrogate key; opportunity_id is indexed but NOT unique.
APPROVALS_DDL = """CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, opportunity_id TEXT NOT NULL, approver TEXT, approver_role TEXT,
  decision TEXT, offer_id TEXT, reason TEXT, channel TEXT, decided_at TEXT, payload_sha TEXT)"""
APPROVALS_COLS = ("opportunity_id", "approver", "approver_role", "decision",
                  "offer_id", "reason", "channel", "decided_at", "payload_sha")

OUTCOMES_DDL = """CREATE TABLE IF NOT EXISTS outcomes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, opportunity_id TEXT NOT NULL, disposition TEXT, reason TEXT,
  value REAL, signal_ids TEXT, recorded_by TEXT, recorded_at TEXT)"""
OUTCOMES_COLS = ("opportunity_id", "disposition", "reason", "value",
                 "signal_ids", "recorded_by", "recorded_at")

APPEND_ONLY = {"approvals": (APPROVALS_DDL, APPROVALS_COLS), "outcomes": (OUTCOMES_DDL, OUTCOMES_COLS)}

# `decisions` is not an audit trail - it is the current picture of one run, rewritten whenever
# that run is recomputed. Several runs exist at once (two as-of dates, a scenario workbook, two
# browser sessions), and they are different worlds: the same opportunity_id means a different
# lead in each. `scope` names the world, so one run can prune its own stale rows without
# deleting another's, and BR03 is enforced against the payload of the run being approved.
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS decisions (
  scope TEXT NOT NULL DEFAULT '', opportunity_id TEXT NOT NULL, asset_id TEXT, subsystem TEXT,
  outcome TEXT, dealer_id TEXT, offer_id TEXT, score INTEGER, band TEXT, urgent INTEGER,
  as_of TEXT, payload TEXT, PRIMARY KEY (scope, opportunity_id));
{APPROVALS_DDL};
CREATE INDEX IF NOT EXISTS ix_approvals_opp ON approvals (opportunity_id, id);
{OUTCOMES_DDL};
CREATE INDEX IF NOT EXISTS ix_outcomes_opp ON outcomes (opportunity_id, id);
CREATE TABLE IF NOT EXISTS llm_usage (
  ts TEXT, feature TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER,
  latency_ms INTEGER, ok INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS llm_eval (ts TEXT, kind TEXT, payload TEXT);
"""


def _now() -> str:
    """Timezone-aware timestamp. A naive local time is ambiguous in an audit trail."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _norm_token(value: str | None) -> str:
    """Normalise a caller-supplied enum token (decision, disposition) before any gate reads it."""
    return str(value or "").strip().upper()


def payload_sha(text: str | None) -> str:
    """Fingerprint of the exact wording a person approved.

    An approval that says only "APPROVED" authorises an action, not a message. If the draft is
    then edited - by a person or by another model run - nobody can tell afterwards whether what
    was sent is what was reviewed. Storing the hash of the reviewed text makes that checkable.
    Whitespace is normalised so a reflowed paragraph is still the same message.
    """
    normalised = " ".join(str(text or "").split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest() if normalised else ""


def _check_money(value: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError("value must be a number") from None
    if not math.isfinite(v):
        raise ValueError("value must be a finite number")
    if v < 0:
        raise ValueError("value cannot be negative")
    return v


class Store:
    """SQLite persistence. Safe to share between threads: each thread gets its own connection."""

    def __init__(self, path: str | Path, as_of: str | None = None, require_authenticated: bool = False,
                 scope: str = ""):
        self.path = str(path)
        self.as_of = as_of
        self.require_authenticated = require_authenticated
        self.scope = scope
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._migrate_append_only()
        self._migrate_decision_scope()
        self.con.executescript(SCHEMA)

    # ------------------------------------------------------------------ connection
    @property
    def con(self) -> sqlite3.Connection:
        """This thread's connection, opened on first use."""
        c = getattr(self._local, "con", None)
        if c is None:
            c = sqlite3.connect(self.path, check_same_thread=False, timeout=30.0, isolation_level=None)
            c.row_factory = sqlite3.Row
            # busy_timeout FIRST. Switching a database to WAL needs an exclusive lock, so on a
            # database not yet in WAL - a fresh deployment, or one created by another tool - the
            # WAL pragma is itself the statement most likely to meet another writer, and with the
            # default zero timeout it raised "database is locked" instead of waiting for it.
            c.execute("PRAGMA busy_timeout=30000")  # wait rather than raise when a write is in flight
            c.execute("PRAGMA journal_mode=WAL")    # concurrent readers alongside one writer
            c.execute("PRAGMA foreign_keys=ON")
            self._local.con = c
        return c

    def _write(self, fn):
        """Run fn inside one immediate transaction, so a validate-then-insert cannot interleave."""
        con = self.con
        con.execute("BEGIN IMMEDIATE")
        try:
            result = fn(con)
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")
        return result

    # ------------------------------------------------------------------ schema
    def _migrate_append_only(self) -> None:
        """Rebuild a pre-existing single-row-per-opportunity table as append-only, keeping its rows."""
        con = self.con
        for name, (ddl, cols) in APPEND_ONLY.items():
            existing = [r["name"] for r in con.execute(f"PRAGMA table_info({name})")]  # noqa: S608 (fixed names)
            if not existing or "id" in existing:
                continue  # table absent (created fresh below) or already migrated
            shared = [c for c in cols if c in existing]
            con.execute("BEGIN IMMEDIATE")
            con.execute(f"ALTER TABLE {name} RENAME TO {name}_legacy")  # noqa: S608
            con.execute(ddl)
            if shared:
                joined = ", ".join(shared)
                # A legacy table could hold a NULL opportunity_id - SQLite does not imply NOT
                # NULL on a TEXT primary key - and the new DDL does declare NOT NULL, so the
                # copy failed and every later Store() failed the same way, with no in-app
                # remedy. An audit row with a missing subject is still an audit row: it is
                # carried over under a visible placeholder rather than dropped or refused.
                select = ", ".join(f"COALESCE({c}, '(unknown)')" if c == "opportunity_id" else c
                                   for c in shared)
                con.execute(  # noqa: S608 (column names come from our own constants)
                    f"INSERT INTO {name} ({joined}) SELECT {select} FROM {name}_legacy ORDER BY rowid")
            con.execute(f"DROP TABLE {name}_legacy")  # noqa: S608
            con.execute("COMMIT")
        self._add_missing_columns()

    def _migrate_decision_scope(self) -> None:
        """Give an older `decisions` table its scope column.

        Unlike approvals and outcomes, this table is derived: every run rewrites it in full, so
        the honest migration of a pre-scope table is to drop it and let the next run refill it.
        Nothing is lost that the engine cannot recompute, and the audit trail is in other tables.
        """
        con = self.con
        existing = {r["name"] for r in con.execute("PRAGMA table_info(decisions)")}
        if existing and "scope" not in existing:
            con.execute("DROP TABLE decisions")

    def _add_missing_columns(self) -> None:
        """Add columns introduced after a database was first created.

        An append-only table must never be rebuilt to gain a column: the rebuild would renumber
        the surrogate keys that order the trail. ALTER TABLE ADD COLUMN leaves existing rows
        alone, with NULL where the new fact was not recorded - which is the honest value.
        """
        con = self.con
        for name, (_, cols) in APPEND_ONLY.items():
            existing = {r["name"] for r in con.execute(f"PRAGMA table_info({name})")}  # noqa: S608
            if not existing:
                continue
            for col in cols:
                if col not in existing:
                    con.execute(f"ALTER TABLE {name} ADD COLUMN {col} TEXT")  # noqa: S608

    # ------------------------------------------------------------------ guards
    def _require_auth(self, authenticated: bool) -> None:
        if self.require_authenticated and not authenticated:
            raise ValueError("this deployment requires an authenticated caller for approvals and outcomes")

    def _open_lead(self, con: sqlite3.Connection, opportunity_id: str) -> sqlite3.Row:
        """The decision row, if it is an open lead from the run this Store belongs to."""
        row = con.execute("SELECT outcome, payload, as_of FROM decisions WHERE scope=? AND opportunity_id=?",
                          (self.scope, opportunity_id)).fetchone()
        if not row or row["outcome"] != "LEAD":
            raise ValueError(f"{opportunity_id} is not an open lead")
        if self.as_of is not None and row["as_of"] != self.as_of:
            # A row left behind by an earlier run is not something anyone should still be approving.
            raise ValueError(f"{opportunity_id} is from an earlier run ({row['as_of']}); re-run the engine")
        return row

    # ------------------------------------------------------------------ writes
    def save_decisions(self, decisions: list[Decision], as_of: str, full_run: bool = False) -> None:
        """Write this run's decisions.

        `full_run=True` says `decisions` is the complete picture: every opportunity that exists.
        Rows left behind by an earlier run - opportunities that disappeared because the workbook
        or a rule changed - are then removed, so the table cannot accumulate leads that the
        engine would no longer produce. A partial caller (one machine re-evaluated by the fast
        lane, one workflow node) must leave the rest of the table alone, so it defaults to False.

        Approvals and outcomes are never touched. They are the audit trail: a decision row can
        stop existing, but the record that somebody approved it must not.
        """
        rows = [(self.scope, d.opportunity_id, d.asset_id, d.subsystem, d.outcome, d.dealer_id, d.offer_id,
                 d.score, d.band, int(d.urgent), as_of, json.dumps(d.to_dict(), default=str))
                for d in decisions]
        keep = {d.opportunity_id for d in decisions}

        def body(con: sqlite3.Connection) -> None:
            con.executemany("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            if full_run:
                # Only this run's own rows. Pruning the whole table deleted the rows another
                # as-of date, another workbook or another browser session was working from, and
                # that session could then approve nothing at all.
                stale = [(self.scope, r["opportunity_id"]) for r in
                         con.execute("SELECT opportunity_id FROM decisions WHERE scope=?", (self.scope,))
                         if r["opportunity_id"] not in keep]
                if stale:
                    con.executemany("DELETE FROM decisions WHERE scope=? AND opportunity_id=?", stale)

        self._write(body)

    def close(self) -> None:
        """Close this thread's connection. Windows cannot replace a database file while it is open."""
        c = getattr(self._local, "con", None)
        if c is not None:
            c.close()
            self._local.con = None

    def approve(self, opportunity_id: str, approver: str, approver_role: str, decision: str,
                reason: str = "", offer_id: str = "", channel: str = "dashboard",
                authenticated: bool = True, payload: str | None = None) -> dict:
        """Record an approval or rejection. Enforces BR03 for every caller.

        The decision token is normalised BEFORE any gate reads it, so a differently-cased spelling
        cannot take a different path through the checks.

        `payload` is the exact message the approver read, if there was one. Its hash is stored, so
        "this was approved" can later be checked against "this was sent".

        A decision can be changed, but deliberately (rules checked inside the write transaction):
        - a reason of at least MIN_REASON characters is needed to reject, and to change a decision
          in either direction;
        - repeating the decision already in force is refused, except re-approving because the
          message wording changed (a new payload), which is how an edited draft gets re-cleared;
        - once an outcome (WON / LOST / DEFERRED) is recorded the decision is locked, so the trail
          can never say "rejected" next to a sale that was recorded as won.
        """
        decision = _norm_token(decision)
        if decision not in DECISIONS:
            raise ValueError("decision must be APPROVED or REJECTED")
        reason = str(reason or "").strip()
        if decision == "REJECTED" and len(reason) < MIN_REASON:
            raise ValueError(f"a reason of at least {MIN_REASON} characters is required when rejecting")
        self._require_auth(authenticated)

        def body(con: sqlite3.Connection) -> dict:
            row = self._open_lead(con, opportunity_id)
            current = con.execute("SELECT decision, payload_sha FROM approvals WHERE opportunity_id=? "
                                  "ORDER BY id DESC LIMIT 1", (opportunity_id,)).fetchone()
            if current:
                if con.execute("SELECT 1 FROM outcomes WHERE opportunity_id=? LIMIT 1", (opportunity_id,)).fetchone():
                    raise ValueError("an outcome is already recorded for this lead, so its decision is locked")
                if current["decision"] == decision:
                    rewording = decision == "APPROVED" and payload_sha(payload) != (current["payload_sha"] or "")
                    if not rewording:
                        raise ValueError(f"this lead is already {decision.lower()}; nothing to change")
                elif len(reason) < MIN_REASON:
                    raise ValueError(f"changing a decision needs a reason of at least {MIN_REASON} characters "
                                     f"(it is currently {current['decision'].lower()})")
            # BR03: an Account-Manager-Only customer can only be APPROVED by the account manager.
            try:
                required = json.loads(row["payload"]).get("approvals_required") or []
            except (TypeError, ValueError):
                required = []
            if decision == "APPROVED" and any(normalise_role(r) == ACCOUNT_MANAGER for r in required) \
                    and normalise_role(approver_role) != ACCOUNT_MANAGER:
                raise ValueError("Account Manager Only customer: account-manager approval required (BR03)")
            sha = payload_sha(payload)
            con.execute(
                f"INSERT INTO approvals ({', '.join(APPROVALS_COLS)}) VALUES (?,?,?,?,?,?,?,?,?)",
                (opportunity_id, approver, approver_role, decision, offer_id, reason, channel, _now(), sha))
            return {"opportunity_id": opportunity_id, "decision": decision, "payload_sha": sha}

        return self._write(body)

    def record_outcome(self, opportunity_id: str, disposition: str, reason: str = "",
                       value: float = 0.0, recorded_by: str = "", authenticated: bool = True) -> dict:
        disposition = _norm_token(disposition)
        if disposition not in DISPOSITIONS:
            raise ValueError("disposition must be WON, LOST or DEFERRED")
        value = _check_money(value)
        self._require_auth(authenticated)

        def body(con: sqlite3.Connection) -> dict:
            appr = con.execute("SELECT decision FROM approvals WHERE opportunity_id=? ORDER BY id DESC LIMIT 1",
                               (opportunity_id,)).fetchone()
            if not appr or appr["decision"] != "APPROVED":
                raise ValueError("an outcome can only be recorded for an approved lead")
            row = con.execute("SELECT payload FROM decisions WHERE scope=? AND opportunity_id=?",
                              (self.scope, opportunity_id)).fetchone()
            if not row:
                raise ValueError(f"{opportunity_id} has no decision on record")
            signal_ids = json.loads(row["payload"]).get("signal_ids") or []
            con.execute(
                f"INSERT INTO outcomes ({', '.join(OUTCOMES_COLS)}) VALUES (?,?,?,?,?,?,?)",
                (opportunity_id, disposition, reason, value, ",".join(signal_ids), recorded_by, _now()))
            return {"opportunity_id": opportunity_id, "disposition": disposition, "linked_signals": signal_ids}

        return self._write(body)

    def log_usage(self, row: dict) -> None:
        self._write(lambda con: con.execute(
            "INSERT INTO llm_usage VALUES (?,?,?,?,?,?,?,?)",
            (row["ts"], row["feature"], row["model"], row["prompt_tokens"], row["completion_tokens"],
             row["latency_ms"], row["ok"], row.get("error", ""))))

    def save_eval(self, kind: str, payload: dict) -> None:
        self._write(lambda con: con.execute(
            "INSERT INTO llm_eval VALUES (?,?,?)", (_now(), kind, json.dumps(payload, default=str))))

    # ------------------------------------------------------------------ reads
    def last_evals(self, kind: str, limit: int = 5) -> list[dict]:
        rows = self.con.execute(
            "SELECT ts, payload FROM llm_eval WHERE kind=? ORDER BY ts DESC, rowid DESC LIMIT ?",
            (kind, limit)).fetchall()
        return [{"ts": r["ts"], **json.loads(r["payload"])} for r in rows]

    def approval_covers(self, opportunity_id: str, text: str) -> bool | None:
        """Does the approval in force cover exactly this wording?

        True / False when a payload was recorded; None when the approval was given without one,
        which is not the same as a mismatch and must not be reported as one.
        """
        row = self.current_approval(opportunity_id)
        if not row or not row.get("payload_sha"):
            return None
        return row["payload_sha"] == payload_sha(text)

    def has_outcome(self, opportunity_id: str) -> bool:
        """True once WON / LOST / DEFERRED is on record; the decision is then locked."""
        return self.con.execute("SELECT 1 FROM outcomes WHERE opportunity_id=? LIMIT 1",
                                (opportunity_id,)).fetchone() is not None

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
        if name == "decisions":
            # This Store belongs to one run, and so does every row it should report.
            return [dict(r) for r in self.con.execute(
                "SELECT * FROM decisions WHERE scope=?", (self.scope,))]
        return [dict(r) for r in self.con.execute(f"SELECT * FROM {name}")]  # noqa: S608 (fixed names)

    def history(self, name: str, opportunity_id: str | None = None) -> list[dict]:
        """The full append-only trail, oldest first - every decision ever recorded."""
        if name not in APPEND_ONLY:
            return self.table(name)
        if opportunity_id:
            return [dict(r) for r in self.con.execute(  # noqa: S608 (fixed names)
                f"SELECT * FROM {name} WHERE opportunity_id=? ORDER BY id", (opportunity_id,))]
        return [dict(r) for r in self.con.execute(f"SELECT * FROM {name} ORDER BY id")]  # noqa: S608
