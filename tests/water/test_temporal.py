from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from energy_forecast.water.comparison import EpisodeResult, compare
from energy_forecast.water.contracts import ObservedState, WaterScenario, fixture, utc
from energy_forecast.water.control import Observation, Supervisor, decide, issue, operate
from energy_forecast.water.forecasting import History, generate, scores, train
from energy_forecast.water.optimization import solve
from energy_forecast.water.simulation import advance


@pytest.fixture(scope="module")
def model():
    c = WaterScenario()
    return train(c, generate(c))


def test_w09_trip_exception_and_known_availability():
    c = WaterScenario(horizon_steps=4)
    s = ObservedState.initial(c)
    f = fixture(c, s)
    rows = tuple(replace(r, available=(False, True)) for r in f.intervals)
    r = solve(c, s, replace(f, intervals=rows))
    assert r.valid and all(not a[0] for a in r.actions)
    s = replace(s, on=(1, 0), age_steps=(1, 2))
    nxt, flow = advance(c, s, rows[0], (1, 0))
    assert nxt.on == (0, 0) and "trip:P1" in flow.events and "minimum_duration:P1" in flow.events


def test_w10_w22_quality_and_expiry():
    c = WaterScenario()
    s = ObservedState.initial(c)
    supervisor = Supervisor()
    reading = Observation(s.time, s.volume_m3, "good", 18, (True, True))
    assert supervisor.observe(c, s, replace(reading, volume_m3=np.nan)) == "invalid_telemetry"
    assert (
        supervisor.observe(c, s, replace(reading, measured_at=s.time - c.step))
        == "stale_or_future_observation"
    )
    assert supervisor.last_valid is None
    assert supervisor.observe(c, s, reading) is None
    assert supervisor.observe(c, s, reading) == "duplicate_or_out_of_order"
    assert (
        supervisor.observe(c, s, replace(reading, measured_at=s.time - c.step))
        == "duplicate_or_out_of_order"
    )
    rec = issue(c, s, reading, "demo", "plan", (1, 0), "accepted")
    assert supervisor.consume(rec, s, reading, s.time + c.step)[1] == "expired"
    assert supervisor.consume(rec, replace(s, volume_m3=65), reading, s.time)[1] == "state_changed"
    assert supervisor.consume(rec, s, reading, s.time) == ((1, 0), "accepted")
    assert supervisor.consume(rec, s, reading, s.time) == (None, "duplicate")
    assert (
        supervisor.observe(
            c, replace(s, time=s.time + c.step), replace(reading, measured_at=s.time + c.step)
        )
        is None
    )


def test_w11_modify_future_leaves_forecast_and_valid_action_unchanged(model):
    h = model.history
    changed = h.data.copy()
    start = 108 * h.day
    changed.loc[start:, "demand_m3h"] += 300
    before = model.predict(start)
    after = replace(model, history=History(changed, h.c)).predict(start)
    assert before == after
    # Use target tolerance of one pumping increment to exercise a concrete, validated recommendation.
    c = replace(h.c, terminal_tolerance_m3=10)
    s = ObservedState.initial(c, before.issued_at)
    a, p = decide(c, s, before, "milp")
    b, q = decide(c, s, after, "milp")
    assert p.valid and q.valid and a == b


def test_w12_w14_purge_reserve_metrics(model):
    h = model.history
    blocks = list(model.metrics["cuts"].values())
    for a, b in zip(blocks[:-1], blocks[1:], strict=True):
        assert utc(a["last_target_exclusive"]) <= utc(b["first_origin"])
    assert len(model.metrics["by_block"]["test"]["ridge"]["by_horizon"]) == 96
    assert scores(np.zeros(2), np.ones(2))["wape"] is None
    assert 0 < model.reserves["ridge"] < h.c.max_m3 - h.c.min_m3
    f = replace(fixture(h.c), reserve_m3=1000)
    assert solve(h.c, ObservedState.initial(h.c), f).status == "infeasible"


def test_w13_w10_degraded_and_blocked(model):
    h = model.history
    ep = operate(h.c, model, 108 * h.day, 12, "level", case="stale_sensor")
    assert [r["mode"] for r in ep.dispatch].count("degraded") == 4
    assert ep.dispatch[-1]["mode"] == "simulation"
    assert all(r["recommendation"] is None for r in ep.dispatch if r["mode"] == "degraded")
    for prev, cur in zip(ep.dispatch[:-1], ep.dispatch[1:], strict=True):
        assert prev["final_m3"] == cur["initial_m3"]
        assert utc(prev["time"]) + h.c.step == utc(cur["time"])
    blocked = operate(h.c, model, 108 * h.day, 12, "level", case="local_sensor_failure")
    assert blocked.blocked_steps == 6 and len(blocked.dispatch) == 6
    limited = operate(h.c, model, 108 * h.day, 8, "milp", case="solver_limit")
    assert any(p["status"] == "unknown" for p in limited.plans)
    assert all(p["issued_at"] == p["target_time"][0] for p in limited.plans)
    for row in limited.dispatch:
        plans = [p for p in limited.plans if p["plan_id"] == row["plan_id"]]
        if plans and plans[0]["validated"]:
            assert row["proposed"] == plans[0]["actions"][0]


def test_w15_w17_disturbances(model):
    h = model.history
    start = 108 * h.day
    clean = operate(h.c, model, start, 8, "tariff")
    for case in ("flat", "spike", "underestimate", "base_spike", "leak"):
        ep = operate(h.c, model, start, 8, "tariff", case=case)
        if case == "flat":
            assert all(r["price_usd_kwh"] == 0.14 for r in ep.dispatch)
        elif case == "leak":
            assert sum(r["loss_m3"] for r in ep.dispatch) > 0
        else:
            key = {
                "spike": "actual_demand_m3h",
                "underestimate": "forecast_m3h",
                "base_spike": "actual_base_kw",
            }[case]
            assert ep.dispatch[4][key] != clean.dispatch[4][key]
    assert clean.dispatch == operate(h.c, model, start, 8, "tariff").dispatch
    assert generate(h.c).equals(h.data)
    assert not generate(replace(h.c, seed=43)).equals(h.data)
    assert train(h.c, h.data).metrics == model.metrics


def test_w16_rejects_different_service():
    c = WaterScenario()
    s = ObservedState.initial(c)
    a, b = [EpisodeResult(name, s, s, closure="fixture") for name in ("a", "b")]
    row = fixture(c, s).intervals[0]
    a.record(c, row, (0, 0), (0, 0), "simulation", "accepted")
    b.record(c, replace(row, loss_m3h=2), (0, 0), (0, 0), "simulation", "accepted")
    result = compare(c, a, b)
    assert result["status"] == "not_comparable" and result["energy_saving_usd"] is None
    assert "different_exogenous_inputs" in result["reasons"]


@pytest.mark.parametrize("start,count", [("2025-04-06T00:00:00Z", 2), ("2025-09-07T01:00:00Z", 0)])
def test_w21_elapsed_horizon_dst(start, count):
    c = WaterScenario(start=start)
    rows = fixture(c).intervals
    assert len(set(r.time for r in rows)) == 96
    assert rows[-1].time + c.step - rows[0].time == timedelta(hours=24)
    local = [r.time.astimezone(ZoneInfo(c.timezone)) for r in rows]
    label = "2025-04-05 23:00" if count else "2025-09-07 00:00"
    assert sum(r.strftime("%Y-%m-%d %H:%M") == label for r in local) == count
    assert all(
        row.price_usd_kwh == c.tariff_usd_kwh_by_hour[t.hour]
        for row, t in zip(rows, local, strict=True)
    )
