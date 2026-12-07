import argparse
import csv
import json
from dataclasses import replace

import numpy as np
import pytest

from energy_forecast.water import cli, evaluation
from energy_forecast.water.comparison import EpisodeResult, sensitivity_summary
from energy_forecast.water.contracts import ObservedState, WaterScenario, fixture
from energy_forecast.water.control import operate
from energy_forecast.water.forecasting import History, generate, train
from energy_forecast.water.optimization import solve
from energy_forecast.water.policies import supervise
from energy_forecast.water.reporting import Run
from energy_forecast.water.validation import audit


@pytest.fixture(scope="module")
def forecaster():
    c = WaterScenario()
    return train(c, generate(c))


def run_cli(command, scenario, root):
    parser = argparse.ArgumentParser()
    cli.register(parser.add_subparsers())
    out = root / "output"
    path = root / "input.json"
    root.mkdir()
    payload = json.dumps(scenario.to_dict())
    path.write_text(payload, encoding="utf-8")
    code = cli.execute(
        parser.parse_args(["water", command, "--scenario", str(path), "--output", str(out)])
    )
    assert path.read_text(encoding="utf-8") == payload
    (folder,) = out.iterdir()
    return code, json.loads((folder / "metrics.json").read_text(encoding="utf-8")), folder


def test_announced_stop_and_forced_outage(tmp_path):
    c = WaterScenario(
        horizon_steps=4,
        initial_on=(1, 0),
        initial_age_minutes=(60, 60),
        demand_m3h_by_hour=(0,) * 24,
    )
    normal = fixture(c)
    outage = replace(
        normal, intervals=tuple(replace(r, available=(False, True)) for r in normal.intervals)
    )
    c = replace(c, announced_intervals=outage.intervals)
    state = ObservedState.initial(c)
    code, result, folder = run_cli("plan", c, tmp_path / "stop")
    assert code == 0 and result["status"] == "optimal"
    with (folder / "dispatch.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 4
    assert all((r["p1_on"], r["p2_on"], float(r["projected_m3"])) == ("0", "0", 66) for r in rows)
    assert solve(c, state, outage).audit.starts == [0, 0]
    assert "0:unavailable" in audit(c, state, outage, ((1, 0),) * 4).violations

    recent = replace(state, age_steps=(1, 4))
    assert not solve(c, recent, outage).valid
    assert supervise(c, recent, outage.intervals[0], (0, 0))[0] is None
    command, reason = supervise(c, recent, normal.intervals[0], (1, 0))
    assert command == (1, 0)
    ep = EpisodeResult("level", recent, recent)
    ep.record(
        c,
        outage.intervals[0],
        command,
        command,
        "normal",
        reason,
        announced_available=normal.intervals[0].available,
    )
    r = ep.dispatch[0]
    assert r["announced_available"][0] and not r["available"][0]
    assert r["command"] == (1, 0) and r["effective"] == (0, 0)
    assert {"trip:P1", "minimum_duration:P1"} <= set(r["events"])
    assert r["pumped_m3"] == 0 and r["final_m3"] == 66
    assert ep.summary(c)["violations"]


def test_frozen_controller_availability(forecaster):
    h = forecaster.history
    first = 108 * h.day
    assert forecaster.available_at == h.times[first]
    for i in (20 * h.day, first - 1):
        for model in ("daily", "weekly", "ridge"):
            with pytest.raises(ValueError, match="disponible desde"):
                forecaster.predict(i, model)
        with pytest.raises(ValueError, match="disponible desde"):
            operate(h.c, forecaster, i, 1, "reserve", case="stale_sensor")
    for name in ("daily", "weekly", "ridge"):
        assert forecaster.predict(first, name).issued_at == h.times[first]
    future = h.data.copy()
    future.loc[first:, "demand_m3h"] += 30
    future.loc[first + 1 :, "base_kw"] += 15
    changed = train(h.c, future)
    for fc in (forecaster, changed):
        assert fc.predict(first, "ridge").intervals == forecaster.predict(first, "ridge").intervals
    c = replace(h.c, terminal_tolerance_m3=10)
    a, b = [operate(c, fc, first, 1, "milp", model="ridge") for fc in (forecaster, changed)]
    assert a.dispatch[0]["recommendation"] == b.dispatch[0]["recommendation"]
    assert a.dispatch[0]["recommendation"]
    assert a.dispatch[0]["actual_demand_m3h"] != b.dispatch[0]["actual_demand_m3h"]


def test_causal_spike_and_policy_isolation(forecaster):
    h = forecaster.history
    start = 108 * h.day
    baseline = h.demand.copy()

    def series(case, policy="tariff", steps=16, factor=None):
        return operate(
            h.c, forecaster, start, steps, policy, model="ridge", case=case, error_factor=factor
        ).dispatch

    def predictions(rows):
        return [r["forecast_m3h"] for r in rows]

    nominal = series("nominal")
    spike = series("spike")
    assert predictions(spike[:9]) == predictions(nominal[:9])
    assert spike[8]["actual_demand_m3h"] == pytest.approx(51.790205, abs=1e-6)
    altered = h.data.copy()
    altered.loc[start + 8, "demand_m3h"] += 30
    expected = replace(forecaster, history=History(altered, h.c)).predict(start + 9, "ridge")
    assert spike[9]["forecast_m3h"] == pytest.approx(expected.intervals[0].demand_m3h)
    assert spike[9]["forecast_m3h"] == pytest.approx(37.459505, abs=1e-6)
    assert nominal[9]["forecast_m3h"] == pytest.approx(22.108170, abs=1e-6)
    other = series("spike", "level")
    assert predictions(other) == predictions(spike) == predictions(series("spike"))
    assert predictions(series("spike", "level")) == predictions(other)
    assert predictions(series("nominal")) == predictions(nominal)
    extended, plain = series("spike", steps=24), series("nominal", steps=24)
    assert len(extended) == len(plain) == 24
    assert extended[19]["forecast_m3h"] != plain[19]["forecast_m3h"]
    assert predictions(extended[20:]) == predictions(plain[20:])
    assert predictions(series("spike", factor=1)) == pytest.approx(predictions(spike))
    assert predictions(series("spike", factor=0)) == [r["actual_demand_m3h"] for r in spike]
    np.testing.assert_array_equal(h.demand, baseline)


@pytest.mark.parametrize("zero", [False, True])
def test_demo_representation(tmp_path, zero):
    c = WaterScenario(horizon_steps=4)
    if zero:
        c = replace(c, demand_m3h_by_hour=(0,) * 24, base_kw_by_hour=(0,) * 24, capacity_kw=0)
    explicit = replace(c, announced_intervals=fixture(c).intervals)
    results = [
        run_cli("demo", config, tmp_path / name)
        for name, config in (("implicit", c), ("explicit", explicit))
    ]
    physical = []
    for code, metrics, folder in results:
        assert code == 0 and metrics["infeasible_check"] == "infeasible"
        assert metrics["known"]["objective_usd"] == pytest.approx(0 if zero else 1.636857142857)
        with (folder / "dispatch.csv").open(encoding="utf-8", newline="") as f:
            physical.append(
                [
                    (r["policy"], r["time"], r["effective"], r["final_m3"], r["served_m3"])
                    for r in csv.DictReader(f)
                    if r["experiment"] == "known_fixture"
                ]
            )
    assert physical[0] and physical[0] == physical[1]


def test_demo_exposes_solver_error(tmp_path, monkeypatch):
    original = evaluation.solve

    def fail(config, state, forecast):
        def broken_adapter(*args, **kwargs):
            raise RuntimeError("adapter unavailable")

        return original(config, state, forecast, adapter=broken_adapter)

    monkeypatch.setattr(evaluation, "solve", fail)
    code, payload, _ = run_cli("demo", WaterScenario(horizon_steps=4), tmp_path / "broken")
    assert code == 4 and payload["known"]["status"] == "error"
    assert "adapter unavailable" in payload["known"]["reason"]


def test_economic_attribution_and_uncertainty(tmp_path):
    c = WaterScenario(seed=43)
    run = Run(tmp_path, c, "benchmark")
    sample = dict(
        experiment="closed_loop_24h",
        case="nominal",
        day=10,
        experimental_model="ridge",
        reference="tariff",
        candidate="milp",
        reference_requested="tariff",
        candidate_requested="milp",
        reference_executed="tariff",
        candidate_executed="milp+local_level",
        reference_fallback_steps=0,
        candidate_fallback_steps=32,
        status="comparable",
        energy_saving_usd=0.125,
        raw_costs_usd=[10.25, 10.125],
        reasons=[],
    )
    excluded = dict(
        sample, day=17, status="not_comparable", energy_saving_usd=None, reasons=["closure"]
    )
    run.comparisons.extend([sample, excluded])
    out = run.finish({}, {})
    md = (out / "RESULTS.md").read_text(encoding="utf-8")
    lines = [r for r in md.splitlines() if "milp → milp+local_level" in r]
    assert len(lines) == 2
    assert "semilla 43 / día 10 / modelo ridge" in lines[0]
    assert "| 32 | 10.25000000 | 10.12500000 | comparable | 0.12500000 |" in lines[0]
    assert "día 17" in lines[1] and "not_comparable | — | closure" in lines[1]
    with (out / "comparisons.csv").open(encoding="utf-8", newline="") as f:
        assert [r["candidate_executed"] for r in csv.DictReader(f)] == ["milp+local_level"] * 2
    yes, no = dict(sample, factor=0), dict(excluded, factor=0.5)
    assert sensitivity_summary([no])["status"] == "no_comparable_pairs"
    assert sensitivity_summary([yes, no])["status"] == "no_observed_loss"
    result = sensitivity_summary(
        [dict(yes, factor=2), no, dict(yes, factor=1, energy_saving_usd=0), yes]
    )
    assert result["first_observed_nonbeneficial_factor"] == 1 and result["comparable"] == 3
