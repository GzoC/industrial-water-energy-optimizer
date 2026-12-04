import json
from dataclasses import replace

import pytest

from energy_forecast.water.comparison import close_episode
from energy_forecast.water.contracts import ObservedState, WaterScenario, fixture
from energy_forecast.water.control import operate
from energy_forecast.water.evaluation import closure, deterministic
from energy_forecast.water.forecasting import generate, train
from energy_forecast.water.optimization import solve
from energy_forecast.water.reporting import Run


@pytest.fixture(scope="module")
def model():
    c = WaterScenario()
    return train(c, generate(c))


def test_measured_and_local_state(model):
    c = model.history.c
    start = 108 * model.history.day
    for volume, action in [(25, (1, 1)), (66, (0, 0))]:
        ep = operate(
            c,
            model,
            start,
            1,
            "level",
            external_sensor=lambda reading, v=volume: replace(reading, volume_m3=v),
        )
        row = ep.dispatch[0]
        assert row["observed_volume_m3"] == volume and row["proposed"] == row["effective"] == action
        assert row["physical_volume_m3"] == 66
        assert row["final_m3"] == pytest.approx(66 + row["pumped_m3"] - row["served_m3"])
    ep = operate(c, model, start, 1, "milp", external_sensor=lambda r: replace(r, volume_m3=25))
    assert ep.plans[0]["initial_state"]["volume_m3"] == 25
    ep = operate(
        c,
        model,
        start,
        1,
        "milp",
        external_sensor=lambda r: replace(r, volume_m3=float("nan")),
        local_sensor=lambda r: replace(r, volume_m3=25),
    )
    assert ep.dispatch[0]["effective"] == (1, 1) and ep.dispatch[0]["forecast_m3h"] is None
    assert ep.dispatch[0]["decision_source"] == "local_level"


@pytest.mark.parametrize("case", ["nominal", "spike", "underestimate"])
def test_scenario_factor_identities(model, case):
    c = model.history.c
    start = 108 * model.history.day

    def rows(policy, factor):
        return operate(c, model, start, 16, policy, case=case, error_factor=factor).dispatch

    reference = rows("tariff", None)
    for factor in (0, 1, 1.5):
        for a, b in zip(reference, rows("level", factor), strict=True):
            actual = a["actual_demand_m3h"]
            assert actual == b["actual_demand_m3h"]
            assert b["forecast_m3h"] == pytest.approx(
                max(0, actual + factor * (a["forecast_m3h"] - actual))
            )


def test_source_after_export(model, tmp_path):
    c = model.history.c
    start = 108 * model.history.day
    run = Run(tmp_path, c, "test")
    expected = {}
    for factor, source in [(None, "operational_forecast"), (0, "retrospective_demand")]:
        ep = operate(c, model, start, 1, "milp", error_factor=factor, run_id=str(factor))
        expected[ep.plans[0]["plan_id"]] = source
        close_episode(c, ep, closure(c, ep.state.time))
        expected[ep.plans[-1]["plan_id"]] = "announced_closure"
        run.episode(ep, {"experimental_model": "ridge", "factor": factor})
    out = run.finish({}, model.metrics)
    for plan in json.loads((out / "plans.json").read_text(encoding="utf8")):
        assert expected[plan["plan_id"]] == plan["forecast_source"]
        assert plan["experimental_model"] == "ridge"
        assert (plan["phase"] == "closure") == (plan["model"] == "common-announced-closure")
        if plan["phase"] == "episode":
            assert plan["reference_model"].startswith("ridge@")


def test_duration_and_diagnostic():
    c = WaterScenario(
        step_minutes=45,
        min_on_minutes=45,
        min_off_minutes=45,
        initial_off_minutes=45,
        horizon_steps=32,
    )
    with pytest.raises(ValueError, match="60 minutos"):
        train(c, generate(c))
    for config, code in [
        (WaterScenario(horizon_steps=1), "terminal_lattice"),
        (WaterScenario(capacity_kw=10), "base_capacity"),
    ]:
        r = solve(config, ObservedState.initial(config), fixture(config))
        assert r.diagnostic["code"] == code and not r.highs_invoked
    c = WaterScenario(horizon_steps=4)
    r = solve(c, ObservedState.initial(c), fixture(c))
    assert r.valid and r.highs_invoked


def test_fixed_attribution(tmp_path):
    for schedule, want in [((), "fixed"), (((1, 1),) * 96, "fixed_with_overrides")]:
        c = WaterScenario(fixed_actions_by_local_slot=schedule)
        run = Run(tmp_path, c, "fixture")
        deterministic(run, c)
        record = run.summaries[0]
        assert record["policy"] == want
        assert record["planned_steps"] == 96
        if schedule:
            assert record["blocked_steps"] > 0
