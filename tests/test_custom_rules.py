"""Dashboard-defined rules (BR16+): validation, effect on decisions, and safety."""
import pytest

from lead_engine.config import load_config
from lead_engine.custom_rules import validate
from lead_engine.engine import evaluate_machine, run

RULE = {"id": "BR16", "name": "High hours", "field": "asset.operating_hours", "operator": ">=", "value": "100",
        "action": "REVIEW", "reason": "Hours above policy limit", "enabled": True}


def _run_with(rules):
    cfg = load_config()
    cfg.raw["custom_rules"] = rules
    return cfg, run(cfg)


def test_valid_rule_passes_validation():
    assert validate([RULE]) == []


@pytest.mark.parametrize("bad, text", [
    ({**RULE, "id": "BR05"}, "built-in"),
    ({**RULE, "field": "asset.nope"}, "field"),
    ({**RULE, "value": "abc"}, "numeric"),
    ({**RULE, "action": "APPROVE"}, "action"),
    ({**RULE, "reason": ""}, "reason"),
    ({**RULE, "operator": "contains"}, "text"),
])
def test_bad_rules_are_rejected(bad, text):
    assert any(text in p for p in validate([bad]))


def test_duplicate_ids_rejected():
    assert any("duplicate" in p for p in validate([RULE, RULE]))


def test_review_rule_turns_leads_into_review_tasks():
    base = run(load_config())
    cfg, res = _run_with([RULE])
    assert len(res.leads) == 0 and len(base.leads) > 0
    d = res.results["AST001"].decisions[0]
    assert d.outcome == "REVIEW" and any(x.rule_id == "BR16" and x.result == "REVIEW" for x in d.rule_results)


def test_rule_that_never_matches_changes_nothing():
    base = run(load_config())
    never = {**RULE, "value": "99999999"}
    _, res = _run_with([never])
    assert [d.opportunity_id for d in res.leads] == [d.opportunity_id for d in base.leads]


def test_malformed_saved_rule_is_ignored_not_fatal():
    """Ignored means ignored. `in ("LEAD", "REVIEW")` also accepted the rule being APPLIED."""
    cfg = load_config()
    cfg.raw["custom_rules"] = [{"id": "BR16", "field": "asset.nope", "operator": "==", "value": "x"}]
    res = evaluate_machine("AST001", run(load_config()).ontology, cfg)
    assert res.outcome == "LEAD"
    assert not [x for d in res.decisions for x in d.rule_results if x.rule_id == "BR16"]


def test_custom_rule_cannot_lift_a_suppression():
    # AST009 is Do Not Contact (BR03); a custom rule must not turn it into anything else
    cfg, res = _run_with([{**RULE, "value": "0", "action": "REVIEW"}])
    assert res.results["AST009"].outcome in ("SUPPRESSED", "REVIEW")
    assert not res.results["AST009"].leads
