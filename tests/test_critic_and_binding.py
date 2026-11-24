"""The draft critic, and binding an approval to the wording that was approved."""
from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace as NS

import pytest

from lead_engine.ai import check_draft, critique_draft
from lead_engine.llm import LLM
from lead_engine.store import Store, payload_sha


def _lead(engine_run, asset="AST001"):
    d = engine_run.results[asset].leads[0]
    return d, engine_run.ontology.machine_context(asset)


def _fake_llm(cfg, payload: dict):
    class Completions:
        def create(self, **kwargs):
            return NS(choices=[NS(message=NS(content=json.dumps(payload), tool_calls=None))])

    return LLM(cfg, client=NS(chat=NS(completions=Completions())))


# ------------------------------------------------------------------ deterministic draft checks
def test_a_clean_draft_passes(engine_run):
    d, ctx = _lead(engine_run)
    text = (f"Dear customer, our records for your {ctx.asset['model']} show the cooling system needs "
            "attention. Shall we arrange a visit?")
    assert check_draft(text, d, ctx)["ok"], check_draft(text, d, ctx)


@pytest.mark.parametrize("bad, expect", [
    ("Your {model} repair will cost $4,500.", "price"),
    ("See TE0011 on your {model}.", "internal"),
    ("This is fully covered under warranty on your {model}.", "Promises"),
    ("Something needs attention.", "which machine"),
    ("", "empty"),
])
def test_an_unsafe_draft_is_caught(engine_run, bad, expect):
    d, ctx = _lead(engine_run)
    text = bad.replace("{model}", str(ctx.asset["model"]))
    result = check_draft(text, d, ctx)
    assert not result["ok"]
    assert any(expect.lower() in p.lower() for p in result["problems"]), result["problems"]


def test_a_do_not_contact_customer_can_never_have_a_draft(engine_run):
    asset = next((a for a, m in engine_run.results.items()
                  if engine_run.ontology.machine_context(a).consent["restriction"] == "DO_NOT_CONTACT"), None)
    assert asset, "the fixture workbook should contain a Do Not Contact customer"
    ctx = engine_run.ontology.machine_context(asset)
    d = engine_run.results["AST001"].leads[0]
    result = check_draft(f"Hello about your {ctx.asset['model']}.", d, ctx)
    assert any("Do Not Contact" in p for p in result["problems"])


# ------------------------------------------------------------------ the critic
def test_the_critic_runs_without_a_model_and_still_blocks(engine_run):
    d, ctx = _lead(engine_run)
    llm = LLM(engine_run.cfg, client=None)
    llm._client = None
    out = critique_draft("Your repair will cost $4,500.", d, ctx, llm)
    assert out["verdict"] == "revise" and out["ai"] is None


def test_the_critic_cannot_wave_through_a_draft_the_checks_reject(engine_run):
    """Even if the model says send, a deterministic problem still means revise."""
    d, ctx = _lead(engine_run)
    llm = _fake_llm(engine_run.cfg, {"verdict": "send", "problems": [], "comment": "Looks fine."})
    out = critique_draft(f"Your {ctx.asset['model']} repair will cost $4,500.", d, ctx, llm)
    assert out["verdict"] == "revise"


def test_the_critic_can_ask_for_a_revision_of_a_technically_clean_draft(engine_run):
    d, ctx = _lead(engine_run)
    clean = f"Dear customer, your {ctx.asset['model']} needs a cooling check. May we book a visit?"
    assert check_draft(clean, d, ctx)["ok"]
    llm = _fake_llm(engine_run.cfg, {"verdict": "revise", "problems": ["Too abrupt"], "comment": "Soften it."})
    out = critique_draft(clean, d, ctx, llm)
    assert out["verdict"] == "revise" and out["ai"]["problems"] == ["Too abrupt"]


def test_a_critic_failure_does_not_block_a_clean_draft(engine_run):
    d, ctx = _lead(engine_run)
    clean = f"Dear customer, your {ctx.asset['model']} needs a cooling check. May we book a visit?"

    class Exploding:
        def create(self, **kwargs):
            raise RuntimeError("no network")

    llm = LLM(engine_run.cfg, client=NS(chat=NS(completions=Exploding())))
    out = critique_draft(clean, d, ctx, llm)
    assert out["verdict"] == "send" and "error" in out["ai"]


# ------------------------------------------------------------------ payload binding
def test_the_same_message_hashes_the_same_whatever_the_whitespace():
    assert payload_sha("Dear   customer,\n\nhello.") == payload_sha("Dear customer, hello.")
    assert payload_sha("") == ""


@pytest.fixture
def store(engine_run, tmp_path):
    s = Store(tmp_path / "t.db", as_of="2026-11-03")
    s.save_decisions(engine_run.decisions, "2026-11-03", full_run=True)
    return s


def _open_lead(engine_run) -> str:
    return next(d.opportunity_id for d in engine_run.leads if "Account manager" not in d.approvals_required)


def test_an_approval_records_the_wording_it_covers(engine_run, store):
    opp = _open_lead(engine_run)
    store.approve(opp, "ravi", "Service Sales Lead", "APPROVED", payload="Hello, may we book a visit?")
    assert store.approval_covers(opp, "Hello, may we book a visit?") is True
    assert store.approval_covers(opp, "Hello, may we book a visit? Also, pay now.") is False


def test_an_approval_given_without_a_message_says_so_rather_than_claiming_a_mismatch(engine_run, store):
    opp = _open_lead(engine_run)
    store.approve(opp, "ravi", "Service Sales Lead", "APPROVED")
    assert store.approval_covers(opp, "anything at all") is None


def test_an_older_database_gains_the_column_without_losing_its_trail(engine_run, tmp_path):
    """A database written before payload binding existed must keep every row, in order."""
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, opportunity_id TEXT NOT NULL, "
        "approver TEXT, approver_role TEXT, decision TEXT, offer_id TEXT, reason TEXT, channel TEXT, decided_at TEXT);"
        "INSERT INTO approvals (opportunity_id, approver, decision) VALUES ('OPP-A', 'old', 'APPROVED');"
        "INSERT INTO approvals (opportunity_id, approver, decision) VALUES ('OPP-A', 'old', 'REJECTED');")
    con.commit()
    con.close()

    s = Store(path)
    trail = s.history("approvals", "OPP-A")
    assert [r["decision"] for r in trail] == ["APPROVED", "REJECTED"]
    assert all(r["payload_sha"] is None for r in trail)
