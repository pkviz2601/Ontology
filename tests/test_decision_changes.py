"""Changing a decision on a lead: allowed, but only deliberately.

The trail is append-only and the latest row is the decision in force, so a decision CAN be changed
(a rejected customer calls back; a draft is edited and must be re-cleared). These tests pin down the
rules that keep that from becoming a loophole. They call the store, which every caller goes through
(dashboard, MCP tools, LangGraph workflow, voice), so the rules cannot be skipped by using another screen.
"""
from __future__ import annotations

import pytest

from lead_engine.store import MIN_REASON, Store

SALES = "Service Sales Lead"


@pytest.fixture
def store(engine_run, tmp_path):
    s = Store(tmp_path / "t.db", as_of="2026-11-03")
    s.save_decisions(engine_run.decisions, "2026-11-03", full_run=True)
    return s


@pytest.fixture
def opp(engine_run) -> str:
    return next(d.opportunity_id for d in engine_run.leads if "Account manager" not in d.approvals_required)


def _decisions(store, opp):
    return [r["decision"] for r in store.history("approvals", opp)]


# ------------------------------------------------------------------ a reason has to be a reason
@pytest.mark.parametrize("reason", ["", "   ", "l", "ok", "\t\n x  "])
def test_a_rejection_needs_a_real_reason(store, opp, reason):
    with pytest.raises(ValueError, match="at least"):
        store.approve(opp, "ravi", SALES, "REJECTED", reason)
    assert not store.history("approvals", opp)


def test_a_rejection_with_a_real_reason_is_recorded_trimmed(store, opp):
    store.approve(opp, "ravi", SALES, "REJECTED", "  customer asked us to wait  ")
    assert store.current_approval(opp)["reason"] == "customer asked us to wait"


def test_approving_a_fresh_lead_needs_no_reason(store, opp):
    store.approve(opp, "ravi", SALES, "APPROVED")
    assert _decisions(store, opp) == ["APPROVED"]


# ------------------------------------------------------------------ repeating is refused
@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_repeating_the_decision_in_force_is_refused(store, opp, decision):
    store.approve(opp, "ravi", SALES, decision, "customer asked us to wait")
    with pytest.raises(ValueError, match="already"):
        store.approve(opp, "sam", SALES, decision.lower(), "customer asked us to wait")
    assert _decisions(store, opp) == [decision]


def test_re_approving_new_wording_is_allowed_and_rebinds_the_approval(store, opp):
    store.approve(opp, "ravi", SALES, "APPROVED", payload="May we book a visit?")
    with pytest.raises(ValueError, match="already"):  # same wording: nothing to change
        store.approve(opp, "ravi", SALES, "APPROVED", payload="May  we book a visit?")
    store.approve(opp, "ravi", SALES, "APPROVED", payload="May we book a visit next week?")
    assert _decisions(store, opp) == ["APPROVED", "APPROVED"]
    assert store.approval_covers(opp, "May we book a visit next week?") is True


# ------------------------------------------------------------------ changing needs a reason
def test_overturning_a_rejection_needs_a_reason(store, opp):
    store.approve(opp, "ravi", SALES, "REJECTED", "customer asked us to wait")
    for weak in ("", "l", "    "):
        with pytest.raises(ValueError, match=f"at least {MIN_REASON}"):
            store.approve(opp, "sam", SALES, "APPROVED", weak)
    store.approve(opp, "sam", SALES, "APPROVED", "customer called back and wants the repair")
    trail = store.history("approvals", opp)
    assert [(r["decision"], r["approver"]) for r in trail] == [("REJECTED", "ravi"), ("APPROVED", "sam")]
    assert store.current_approval(opp)["decision"] == "APPROVED"


def test_withdrawing_an_approval_needs_a_reason(store, opp):
    store.approve(opp, "ravi", SALES, "APPROVED")
    with pytest.raises(ValueError, match="at least"):
        store.approve(opp, "ravi", SALES, "REJECTED", "no")
    store.approve(opp, "ravi", SALES, "REJECTED", "machine was sold last week")
    assert _decisions(store, opp) == ["APPROVED", "REJECTED"]


# ------------------------------------------------------------------ an outcome locks it
def test_an_outcome_locks_the_decision(store, opp):
    store.approve(opp, "ravi", SALES, "APPROVED")
    store.record_outcome(opp, "WON", "signed", 5000.0, "ravi")
    assert store.has_outcome(opp)
    with pytest.raises(ValueError, match="locked"):
        store.approve(opp, "ravi", SALES, "REJECTED", "customer changed their mind")
    with pytest.raises(ValueError, match="locked"):
        store.approve(opp, "ravi", SALES, "APPROVED", payload="new wording after the sale")
    assert _decisions(store, opp) == ["APPROVED"]
    assert store.current_approval(opp)["decision"] == "APPROVED"  # never "rejected" next to a WON


def test_br03_still_applies_when_a_decision_is_overturned(engine_run, store):
    am = next(d for d in engine_run.leads if "Account manager" in d.approvals_required)
    store.approve(am.opportunity_id, "ravi", SALES, "REJECTED", "customer asked us to wait")
    with pytest.raises(ValueError, match="BR03"):
        store.approve(am.opportunity_id, "ravi", SALES, "APPROVED", "customer called back, wants it")
    store.approve(am.opportunity_id, "anna", "Account Manager", "APPROVED", "customer called back, wants it")
    assert _decisions(store, am.opportunity_id) == ["REJECTED", "APPROVED"]
