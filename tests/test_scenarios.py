"""The demo scenarios still do what they say.

Each scenario on the Live Demo page promises a specific outcome - "close the open repair and this
becomes a lead". If a rule changes and the promise stops holding, the demo quietly starts lying.
This is the test that stops that happening.
"""
from __future__ import annotations

import pytest

from lead_engine.scenarios import SCENARIOS, verify
from lead_engine.source import sheets


@pytest.fixture(scope="module")
def results(engine_run, tmp_path_factory):
    return {row["scenario"]: row for row in verify(engine_run.cfg, tmp_path_factory.mktemp("scenarios"))}


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.key)
def test_scenario_reaches_the_outcome_it_promises(scenario, results):
    row = results[scenario.key]
    assert row["after"] == scenario.expect, (
        f"{scenario.key}: {scenario.asset_id} went {row['before']} -> {row['after']}, "
        f"but the page tells the audience it becomes {scenario.expect}")


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.key)
def test_scenario_actually_changes_something(scenario, results):
    row = results[scenario.key]
    assert row["before"] != row["after"], f"{scenario.key} changes nothing: a demo step that does nothing is worse than none"


def test_the_shipped_workbook_is_never_written_to(engine_run, tmp_path_factory):
    before = engine_run.cfg.source.signature()
    verify(engine_run.cfg, tmp_path_factory.mktemp("sandbox"))
    assert engine_run.cfg.source.signature() == before


def test_a_scenario_copy_is_still_a_valid_workbook(engine_run, tmp_path_factory):
    from lead_engine.scenarios import apply
    src = apply(SCENARIOS[0], engine_run.cfg, tmp_path_factory.mktemp("copy"))
    assert len(sheets(src)) >= 12
