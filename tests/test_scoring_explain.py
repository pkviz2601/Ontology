"""The worded score explanation on the About page must always equal the engine's real score."""
from lead_engine.signals import build_signals, correlate
from ui.scoring_view import explain_score


def test_explanation_matches_engine_for_every_lead(engine_run):
    r, cfg = engine_run, engine_run.cfg
    max_quote = float(r.ds.quotes["amount"].max())
    assert r.leads
    for d in r.leads:
        ctx = r.ontology.machine_context(d.asset_id)
        cl = next(c for c in correlate(build_signals(ctx, cfg), cfg) if set(c.ids) == set(d.signal_ids))
        steps = explain_score(d, cl, cfg, max_quote)
        assert {x["key"]: x["points"] for x in steps} == d.score_breakdown, d.opportunity_id
        assert sum(x["points"] for x in steps) == d.score
        assert all(x["why"] for x in steps)
