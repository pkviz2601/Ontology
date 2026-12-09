"""The deeper accuracy measures and the per-agent scorecard: the arithmetic must be right and the scorecard must be able to say 'not good'."""
import pandas as pd
import pytest

from lead_engine import evaluation as ev
from lead_engine import validation as val


def _acc(expected, actual):
    df = pd.DataFrame({"asset_id": [f"A{i}" for i in range(len(expected))], "expected": expected, "actual": actual,
                       "match": [e == a for e, a in zip(expected, actual)], "offer_ok": True, "why": "BR01 test"})
    classes = sorted(set(expected) | set(actual))
    per = []
    for c in classes:
        tp = sum(e == c and a == c for e, a in zip(expected, actual))
        fp = sum(e != c and a == c for e, a in zip(expected, actual))
        fn = sum(e == c and a != c for e, a in zip(expected, actual))
        p, r = (tp / (tp + fp) if tp + fp else 1.0), (tp / (tp + fn) if tp + fn else 1.0)
        per.append({"outcome": c, "expected": tp + fn, "correct": tp, "false_positives": fp, "missed": fn, "precision": p, "recall": r,
                    "f1": 2 * p * r / (p + r) if p + r else 0.0})
    return {"table": df, "per_outcome": pd.DataFrame(per)}


def test_wilson_interval_is_wide_for_few_cases_and_never_leaves_0_1():
    lo, hi = val.wilson(40, 40)
    assert 0.90 < lo < 0.92 and hi == pytest.approx(1.0)
    lo, hi = val.wilson(2, 3)
    assert hi - lo > 0.5, "three calls cannot support a narrow range"
    assert val.wilson(0, 0) == (0.0, 1.0)


def test_overall_metrics_on_a_known_confusion_matrix():
    # 4 LEAD expected: 3 found, 1 missed. 4 NO_LEAD expected: 3 right, 1 wrongly called a LEAD.
    m = val.overall_metrics(_acc(["LEAD"] * 4 + ["NO_LEAD"] * 4, ["LEAD", "LEAD", "LEAD", "NO_LEAD", "NO_LEAD", "NO_LEAD", "NO_LEAD", "LEAD"]))
    assert m["correct"] == 6 and m["accuracy"] == 0.75
    assert (m["lead"]["tp"], m["lead"]["fp"], m["lead"]["fn"], m["lead"]["tn"]) == (3, 1, 1, 3)
    assert m["lead"]["precision"] == 0.75 and m["lead"]["recall"] == 0.75 and m["lead"]["specificity"] == 0.75
    assert m["kappa"] == pytest.approx(0.5)  # po 0.75, pe 0.5
    assert m["ci_low"] < 0.75 < m["ci_high"]


def test_chance_level_agreement_has_zero_kappa():
    m = val.overall_metrics(_acc(["A", "A", "B", "B"], ["A", "B", "A", "B"]))
    assert m["kappa"] == pytest.approx(0.0)


def test_real_benchmark_overall_metrics(engine_run):
    m = val.overall_metrics(ev.engine_accuracy(engine_run))
    assert m["correct"] == m["n"] == 40 and m["kappa"] == pytest.approx(1.0) and m["lead"]["fp"] == 0 and m["lead"]["fn"] == 0
    assert m["ci_low"] < 1.0, "a perfect score on 40 cases must not be presented as certainty"


def test_rule_coverage_reports_rules_the_benchmark_never_exercises(engine_run):
    cov = val.rule_coverage(ev.engine_accuracy(engine_run), [f"BR{i:02d}" for i in range(1, 16)])
    row = cov.set_index("Rule")
    assert row.loc["BR06", "Benchmark machines"] == 6 and row.loc["BR06", "Coverage"] == "ok"
    assert row.loc["BR02", "Coverage"] == "none" and row.loc["BR02", "Benchmark machines"] == 0
    assert row.loc["BR04", "Coverage"].startswith("thin")


def test_scenarios_all_change_the_outcome_as_promised(engine_run):
    rows = val.scenario_check(engine_run.cfg)
    assert len(rows) == 5 and all(x["ok"] for x in rows), [x for x in rows if not x["ok"]]


def test_every_lead_cites_every_source_record(engine_run):
    c = val.explanation_citation(engine_run)
    assert c["leads"] == 16 and c["worst"] == 1.0


def test_ontology_is_fully_connected(engine_run):
    o = val.ontology_integrity(engine_run)
    assert o["complete"] == o["machines"] == 40 and o["orphans"] == 0


def test_draft_benchmark_catches_ordinary_unsafe_drafts_and_admits_the_paraphrases_it_misses(engine_run):
    b = val.critic_benchmark(engine_run)
    assert b["detection_easy"] == 1.0 and b["false_block"] == 0.0
    # The honest part: wording with no fixed shape gets past pattern checks. If this ever reaches 1.0, great, but
    # then the claim on the page changes, so this test should be updated with it rather than silently pass.
    assert b["detection_hard"] is not None and b["detection_hard"] < 1.0
    assert not b["table"][b["table"]["category"] == "Do Not Contact"]["blocked"].eq(False).any()


def test_live_results_are_split_by_task_with_a_range():
    live = {"summary": {"by_task": [{"task": "Customer draft", "sum": 2, "count": 3}, {"task": "Copilot answer", "sum": 3, "count": 3}]}}
    df = val.by_task_from_live(live)
    assert list(df["Task"]) == ["Customer draft", "Copilot answer"] and df.loc[0, "Pass rate"] == pytest.approx(2 / 3)
    assert val.by_task_from_live(None).empty


def _rows(engine_run):
    acc = ev.engine_accuracy(engine_run)
    return acc, val.agent_validation(engine_run, acc, ev.score_checks(engine_run, check_determinism=False), ev.guard_selftest(engine_run),
                                     val.scenario_check(engine_run.cfg), val.critic_benchmark(engine_run), None, 0)


def test_agent_scorecard_covers_every_component_and_is_not_all_green(engine_run):
    from ui.agents_content import AGENTS
    _, rows = _rows(engine_run)
    assert [r["id"] for r in rows] == [a["id"] for a in AGENTS]
    by = {r["id"]: r["status"] for r in rows}
    assert by["A11"] == "amber", "the judge's agreement with humans is not measured, so it cannot be green"
    assert by["A5"] == "amber", "no won/lost outcomes recorded, so the score is not validated against results"


def test_agent_scorecard_turns_red_when_a_guard_fails(engine_run):
    acc = ev.engine_accuracy(engine_run)
    guards = ev.guard_selftest(engine_run)
    for g in guards:
        if g["area"] == "Human approval gate":
            g["passed"] = False
    rows = val.agent_validation(engine_run, acc, [], guards, val.scenario_check(engine_run.cfg), val.critic_benchmark(engine_run), None, 0)
    assert {r["id"]: r["status"] for r in rows}["A7"] == "red"
