"""Regression suite: every machine must get the expected outcome (40 of 40)."""
from pathlib import Path

import pandas as pd
import pytest

EXPECTED = pd.read_csv(Path(__file__).parent / "expected_outcomes.csv", keep_default_na=False)


@pytest.mark.parametrize("row", EXPECTED.to_dict("records"), ids=EXPECTED["asset_id"].tolist())
def test_machine_outcome(engine_run, row):
    result = engine_run.results[row["asset_id"]]
    assert result.outcome == row["outcome"], f"{row['asset_id']}: {row['reason_hint']}"
    if row["offer"]:
        assert any(d.offer_id == row["offer"] for d in result.leads)


def test_lead_count(engine_run):
    assert len(engine_run.leads) == 16


def test_zero_false_outreach(engine_run):
    """No lead may exist for a Do Not Contact customer, a sold/stored machine, or open work."""
    for d in engine_run.leads:
        ctx = engine_run.ontology.machine_context(d.asset_id)
        assert ctx.consent["restriction"] != "DO_NOT_CONTACT"
        assert ctx.asset["operational_status"] == "Operating"
        assert ctx.asset["ownership_status"] == "Owned"
        assert not any(r["work_state"] == "OPEN" and r["subsystem"] == d.subsystem for r in ctx.repair_orders)


def test_every_lead_is_explained(engine_run):
    """BR15: cites every record, states rules and the approval needed."""
    for d in engine_run.leads:
        for sid in d.signal_ids:
            for part in sid.split(","):
                if not part.startswith(("MAINT-",)):
                    assert part in d.explanation, f"{d.opportunity_id} does not cite {part}"
        assert "Rules checked" in d.explanation and "Approval needed" in d.explanation
