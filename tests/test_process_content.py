"""Process and ROI arithmetic: weights, totals and the payback maths must follow from the tables, not from typed text."""
from ui import process_content as pc

SH = {"all": 1.0, "lead": 0.2, "review": 0.1}
A = {**pc.DEFAULTS}


def test_as_is_weights_steps_by_how_often_they_apply():
    t = pc.as_is_totals(SH)
    expected = sum(s[4] * SH[s[8]] for s in pc.AS_IS)
    assert abs(t["staff_mins"] - expected) < 1e-9
    assert abs(t["days"] - (t["staff_mins"] + t["wait_mins"]) / 480) < 1e-9


def test_to_be_separates_engine_time_from_human_time():
    t = pc.to_be_totals(SH)
    assert t["agent_secs"] == sum(s[5] * SH[s[10]] for s in pc.TO_BE if not s[7])
    assert t["human_secs"] == sum(s[5] * SH[s[10]] for s in pc.TO_BE if s[7])
    assert t["human_secs"] > 0 and t["agent_secs"] > 0


def test_every_human_step_is_a_person_and_no_step_contacts_a_customer_alone():
    for s in pc.TO_BE:
        if "send" in s[1].lower():
            assert s[7], "sending the message must be a human step"


def test_staff_time_falls_and_decision_gets_faster():
    assert pc.to_be_totals(SH)["human_secs"] / 60 < pc.as_is_totals(SH)["staff_mins"]
    assert pc.to_be_totals(SH)["days"] < pc.as_is_totals(SH)["days"]


def test_roi_arithmetic_is_consistent():
    x = pc.roi(SH, 8, 40, A)
    assert abs(x["saved_hours"] - (x["hours_before"] - x["hours_after"])) < 1e-9
    assert abs(x["net_year"] - (x["saving"] - x["run_cost"])) < 1e-9
    assert x["build"] == pc.build_days() * A["rate_day"]
    assert abs(x["payback_months"] - x["build"] / x["net_year"] * 12) < 1e-9


def test_roi_scales_with_portfolio_and_reports_no_payback_when_loss_making():
    small, big = pc.roi(SH, 8, 40, A), pc.roi(SH, 8, 400, {**A, "machines": 400})
    assert big["saving"] > small["saving"] and big["payback_months"] < small["payback_months"]
    assert pc.roi(SH, 0, 1, {**A, "machines": 1, "hosting_year": 1e9})["payback_months"] == float("inf")


def test_shares_are_live_and_capped():
    assert pc.shares(40, 8, 4) == {"all": 1.0, "lead": 0.2, "review": 0.1}
    assert pc.shares(0, 5, 5)["lead"] == 1.0
