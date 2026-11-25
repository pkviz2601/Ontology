"""The MCP tool server's guardrails, exercised rather than described.

`tests/test_agents_content.py` asserts that no agent may contact a customer or approve alone -
but it reads that from a hand-written table in `ui/agents_content.py`, so it holds whatever the
table says. These tests call the tools. Deleting the read-back check, the dealer-scope check or
the BR03 check in `lead_engine/mcp_server.py` makes them fail.
"""
from __future__ import annotations

import pytest

from lead_engine import mcp_server as mcp
from lead_engine.principal import Principal
from lead_engine.store import Store


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The real module, with its store pointed at a scratch database."""
    store = Store(tmp_path / "mcp.db", as_of=str(mcp._RUN.cfg.as_of.date()))
    store.save_decisions(mcp._RUN.decisions, str(mcp._RUN.cfg.as_of.date()), full_run=True)
    monkeypatch.setattr(mcp, "_STORE", store)
    return store


def _lead(**where):
    return next(d for d in mcp._RUN.decisions
                if d.outcome == "LEAD" and all(getattr(d, k) == v for k, v in where.items()))


def _open_lead():
    return next(d for d in mcp._RUN.decisions
                if d.outcome == "LEAD" and "Account manager" not in d.approvals_required)


def test_a_voice_or_tool_caller_must_read_the_action_back_first(server, monkeypatch):
    """VR01: off the dashboard, nothing is approved until the caller confirms it read it out."""
    monkeypatch.setattr(mcp, "PRINCIPAL", Principal("ravi", "Account Manager", None, True, "voice"))
    d = _open_lead()
    out = mcp.approve_outreach(d.opportunity_id, "APPROVED")
    assert "confirmed=True" in out.get("error", "")
    assert not server.history("approvals", d.opportunity_id)

    out = mcp.approve_outreach(d.opportunity_id, "APPROVED", confirmed=True)
    assert "error" not in out, out
    assert [r["decision"] for r in server.history("approvals", d.opportunity_id)] == ["APPROVED"]


def test_a_tool_caller_cannot_approve_outside_its_dealer(server, monkeypatch):
    d = _open_lead()
    elsewhere = next(x.dealer_id for x in mcp._RUN.decisions if x.dealer_id and x.dealer_id != d.dealer_id)
    monkeypatch.setattr(mcp, "PRINCIPAL", Principal("mallory", "Account Manager", elsewhere, True, "mcp"))
    out = mcp.approve_outreach(d.opportunity_id, "APPROVED", confirmed=True)
    assert "not in your dealer scope" in out.get("error", "")
    assert not server.history("approvals", d.opportunity_id)


def test_br03_survives_the_tool_path_whichever_layer_catches_it(server, monkeypatch):
    """Two layers check this: the tool, for a clear message, and the store, authoritatively.

    Deleting the tool's check does not open the gate - the store still refuses and the tool
    reports its reason - which is the point of having both.
    """
    d = next((x for x in mcp._RUN.decisions
              if x.outcome == "LEAD" and "Account manager" in x.approvals_required), None)
    assert d, "the fixture workbook should contain an Account-Manager-Only lead"
    monkeypatch.setattr(mcp, "PRINCIPAL", Principal("sam", "Service Sales Lead", None, True, "mcp"))
    out = mcp.approve_outreach(d.opportunity_id, "APPROVED", confirmed=True)
    assert "BR03" in out.get("error", "")
    assert not server.history("approvals", d.opportunity_id)


def test_a_read_tool_is_scoped_to_the_principals_dealer(monkeypatch):
    d = _lead()
    elsewhere = next(x.dealer_id for x in mcp._RUN.decisions if x.dealer_id and x.dealer_id != d.dealer_id)
    monkeypatch.setattr(mcp, "PRINCIPAL", Principal("mallory", "Account Manager", elsewhere, True, "mcp"))
    assert "error" in mcp.check_rules(d.asset_id)


def test_no_write_tool_accepts_an_identity_argument():
    """Identity comes from the launching environment. An LLM chooses arguments; it must not choose this."""
    import inspect

    for tool in (mcp.approve_outreach, mcp.record_outcome):
        names = set(inspect.signature(tool).parameters)
        assert not names & {"approver", "approver_role", "role", "dealer_id", "channel",
                            "authenticated", "user", "user_id"}, f"{tool.__name__}: {names}"


def test_an_outcome_cannot_be_recorded_before_an_approval(server, monkeypatch):
    monkeypatch.setattr(mcp, "PRINCIPAL", Principal("ravi", "Account Manager", None, True, "mcp"))
    d = _open_lead()
    assert "error" in mcp.record_outcome(d.opportunity_id, "WON")
