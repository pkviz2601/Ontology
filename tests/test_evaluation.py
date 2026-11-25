"""Evaluation, usage tracking and cost: the numbers the business page shows must be right."""
import pytest
from types import SimpleNamespace as NS

from lead_engine import evaluation as ev
from lead_engine.llm import LLM
from lead_engine.store import Store


def test_engine_accuracy_is_full_on_the_benchmark(engine_run):
    a = ev.engine_accuracy(engine_run)
    assert a["matched"] == a["total"] == 40 and a["offers_ok"] == 40
    assert (a["per_outcome"]["f1"] == 1.0).all()


def test_score_checks_all_pass(engine_run):
    bad = [c for c in ev.score_checks(engine_run) if not c["passed"]]
    assert not bad, bad


def test_guard_selftest_catches_every_bad_case(engine_run):
    rows = ev.guard_selftest(engine_run)
    assert len(rows) >= 10 and all(x["passed"] for x in rows), [x for x in rows if not x["passed"]]


def test_sensitivity_shape_and_range(engine_run):
    """`between(-1, 1)` is guaranteed for any correlation, so it tests nothing on its own."""
    df = ev.sensitivity(engine_run.leads, engine_run.cfg)
    assert len(df) == 10
    assert df["Rank correlation"].notna().all(), df
    # Nudging one weight must not reshuffle the board: these are small perturbations.
    assert (df["Rank correlation"] > 0.5).all(), df


def test_cost_formula():
    p = {"input_per_million_tokens": 2.5, "output_per_million_tokens": 10.0}
    assert abs(ev.cost(1_000_000, 0, p) - 2.5) < 1e-9
    assert abs(ev.cost(0, 1_000_000, p) - 10.0) < 1e-9
    assert abs(ev.cost(2000, 500, p) - 0.01) < 1e-9


def _llm_with_usage(cfg, store):
    class Comp:
        def create(self, **_):
            return NS(choices=[NS(message=NS(content="OK", tool_calls=None))],
                      usage=NS(prompt_tokens=120, completion_tokens=30, total_tokens=150))
    llm = LLM(cfg, client=NS(chat=NS(completions=Comp())))
    llm.usage_sink = store.log_usage
    return llm


def test_every_call_is_recorded_with_tokens_and_feature(engine_run):
    store = Store(":memory:")
    llm = _llm_with_usage(engine_run.cfg, store)
    llm.complete("s", "u", feature="rewrite")
    llm.complete("s", "u", feature="draft")
    df = ev.usage_frame(store)
    assert list(df["feature"]) == ["rewrite", "draft"]
    assert (df["prompt_tokens"] == 120).all() and (df["completion_tokens"] == 30).all() and (df["ok"] == 1).all()


def test_failed_call_is_recorded_and_still_raises(engine_run):
    store = Store(":memory:")

    class Boom:
        def create(self, **_):
            raise TimeoutError("slow")
    llm = LLM(engine_run.cfg, client=NS(chat=NS(completions=Boom())))
    llm.usage_sink = store.log_usage
    try:
        llm.complete("s", "u", feature="judge")
        raised = False
    except TimeoutError:
        raised = True
    row = store.table("llm_usage")[0]
    assert raised and row["ok"] == 0 and row["error"] == "TimeoutError" and row["feature"] == "judge"


def test_broken_sink_never_breaks_a_user_action(engine_run):
    llm = _llm_with_usage(engine_run.cfg, Store(":memory:"))
    llm.usage_sink = lambda row: 1 / 0
    assert llm.complete("s", "u") == "OK"


def test_pricing_is_configured(engine_run):
    """Asserting two config literals are positive runs no code; price a real call instead."""
    pr = engine_run.cfg.llm["pricing"]
    assert pr["input_per_million_tokens"] > 0 and pr["output_per_million_tokens"] > 0
    cost = ev.cost(1_000_000, 1_000_000, pr)
    assert cost == pytest.approx(pr["input_per_million_tokens"] + pr["output_per_million_tokens"])


def test_live_eval_runs_with_a_fake_model_and_records_cost(engine_run):
    from lead_engine.llm import RECORD_ID
    store = Store(":memory:")
    ids = " ".join(sorted(set(RECORD_ID.findall(engine_run.leads[0].explanation))))

    class Comp:
        def create(self, **kw):
            sys_msg = kw["messages"][0]["content"]
            if "evaluator" in sys_msg:
                txt = '{"verdict": "pass", "clarity": 5}'
            else:
                txt = f"Looks fine {ids}"
            return NS(choices=[NS(message=NS(content=txt, tool_calls=None))], usage=NS(prompt_tokens=100, completion_tokens=40))
    llm = LLM(engine_run.cfg, client=NS(chat=NS(completions=Comp())))
    llm.usage_sink = store.log_usage
    res = ev.live_llm_eval(engine_run, llm, store, n_leads=1, copilot=False)
    assert res["summary"]["calls"] == 3 and res["summary"]["model_calls"] == 3
    assert res["summary"]["prompt_tokens"] == 300 and store.last_evals("live")
