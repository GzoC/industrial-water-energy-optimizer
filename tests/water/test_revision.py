import csv
import json
from dataclasses import replace

import numpy as np
import pytest

from energy_forecast.water.comparison import close_episode
from energy_forecast.water.contracts import ObservedState, WaterScenario, fixture
from energy_forecast.water.control import operate
from energy_forecast.water.evaluation import closure, deterministic
from energy_forecast.water.forecasting import History, generate, train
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
    with (out / "dispatch.csv").open(encoding="utf8", newline="") as source:
        for row in csv.DictReader(source):
            if row["phase"] == "episode":
                assert float(row["forecast_next_m3"]) == pytest.approx(
                    float(row["observed_volume_m3"])
                    + float(row["pumped_m3"])
                    - c.hours * float(row["forecast_m3h"])
                    - float(row["loss_m3"])
                )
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
    assert solve(c, ObservedState.initial(c), fixture(c)).valid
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
        folder = run.finish({}, {})
        with (folder / "episodes.csv").open(encoding="utf-8", newline="") as source:
            episodes = list(csv.DictReader(source))
        record = episodes[0]
        assert record["policy"] == want
        assert int(record["planned_steps"]) == 96
        assert int(record["comparison_pairs"]) == 1
        if not schedule:
            assert int(record["comparable_pairs"]) == 1
            milp = next(r for r in episodes if r["policy"] == "milp")
            assert int(milp["service_plans"]) == 1
        if schedule:
            assert int(record["blocked_steps"]) > 0


def test_operational_decision_uses_only_available_power_and_demand(model):
    history = model.history
    start = 108 * history.day
    c = replace(history.c, terminal_tolerance_m3=10)
    changed = history.data.copy()
    changed.loc[start:, "demand_m3h"] += 200
    changed.loc[start + 1 :, "base_kw"] += 100
    altered = replace(model, history=History(changed, c))
    original = operate(c, model, start, 1, "milp")
    perturbed = operate(c, altered, start, 1, "milp")
    for ep in (original, perturbed):
        row = ep.dispatch[0]
        assert ep.plans[0]["validated"] and row["recommendation"]
        assert (
            ep.plans[0]["base_kw"][0]
            == row["observed_base_kw"]
            == row["actual_base_kw"]
            == history.base[start]
        )
        assert row["site_kw"] * c.hours == pytest.approx(
            row["actual_base_kw"] * c.hours + row["pump_kwh"]
        )
    assert original.plans[0]["demand_m3h"] == perturbed.plans[0]["demand_m3h"]
    assert original.plans[0]["base_kw"] == perturbed.plans[0]["base_kw"]
    assert original.dispatch[0]["recommendation"] == perturbed.dispatch[0]["recommendation"]
    assert original.dispatch[0]["served_m3"] != perturbed.dispatch[0]["served_m3"]


def test_retrospective_spike_enters_and_leaves_lookahead(model):
    c = model.history.c
    start = 108 * model.history.day
    ep = operate(c, model, start, 16, "milp", case="spike", error_factor=0)
    plan = ep.plans[0]
    expected = model.history.demand[start : start + c.horizon_steps].copy()
    expected[8:12] += 30
    assert plan["demand_m3h"] == pytest.approx(expected)
    assert len(ep.dispatch) >= 12
    assert [r["actual_demand_m3h"] for r in ep.dispatch] == pytest.approx(
        expected[: len(ep.dispatch)]
    )


def test_duration_labels_cover_one_and_four_elapsed_hours(model):
    history = model.history
    c = history.c
    origins = history.origins("test", history.day)
    targets = origins[:, None] + np.arange(4)
    daily_error_m3 = (history.demand[targets - history.day] - history.demand[targets]).sum(
        axis=1
    ) * 0.25
    assert model.metrics["by_block"]["test"]["daily"]["volume_errors"]["1h"][
        "mae_m3"
    ] == pytest.approx(np.abs(daily_error_m3).mean())
    ep = operate(c, model, 108 * history.day, history.day // 6, "tariff")
    assert (ep.state.time - ep.initial.time).total_seconds() == 4 * 3600
