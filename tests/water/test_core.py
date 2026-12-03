from dataclasses import replace
from datetime import timedelta
from itertools import product
from types import SimpleNamespace

import numpy as np
import pytest

from energy_forecast.water.comparison import EpisodeResult, close_episode, compare
from energy_forecast.water.contracts import ObservedState, WaterScenario, fixture
from energy_forecast.water.optimization import solve
from energy_forecast.water.policies import ACTIONS, propose
from energy_forecast.water.simulation import advance
from energy_forecast.water.validation import audit


def test_w01_w02_known_day_and_conversion():
    c = WaterScenario()
    s = ObservedState.initial(c)
    f = fixture(c)
    actions = [propose(c, s, r, "fixed") for r in f.intervals]
    check = audit(c, s, f, actions)
    assert not check.violations
    assert c.hours * 40 == 10 and c.hours * 4 == 1
    assert check.volumes_m3[-1] == 66 and (min(check.volumes_m3), max(check.volumes_m3)) == (66, 81)
    assert max(check.site_kw) == pytest.approx(35.94562212)
    assert check.starts == [12, 3]
    served = 0.0
    for row, action in zip(f.intervals, actions, strict=True):
        s, flow = advance(c, s, row, action)
        served += flow.served_m3
        assert flow.pump_cost_usd == pytest.approx(
            c.hours * (flow.site_kw - row.base_kw) * row.price_usd_kwh
        )
    assert served == 840


@pytest.mark.parametrize(
    "volume, demand, action, loss", [(2, 120, (0, 0), 4), (119, 0, (1, 1), 0), (0, 20, (0, 0), 8)]
)
def test_w03_conservation(volume, demand, action, loss):
    c = WaterScenario()
    s = replace(ObservedState.initial(c), volume_m3=volume)
    r = replace(fixture(c).intervals[0], demand_m3h=demand, loss_m3h=loss)
    nxt, flow = advance(c, s, r, action)
    assert nxt.volume_m3 == pytest.approx(
        volume + flow.pumped_m3 - flow.loss_m3 - flow.served_m3 - flow.overflow_m3
    )
    assert flow.served_m3 + flow.unmet_m3 == demand * c.hours
    assert flow.unmet_m3 or flow.overflow_m3


@pytest.mark.parametrize("start_on", [(0, 0), (1, 0)])
def test_w04_oracle(start_on):
    c = WaterScenario(horizon_steps=5, terminal_tolerance_m3=5, solver_seconds=60)
    s = replace(ObservedState.initial(c), on=start_on)
    f = fixture(c, s)
    best = float("inf")
    # Rebuild every small schedule independently of audit and solver.
    for actions in product(ACTIONS, repeat=5):
        v = s.volume_m3
        old = s.on
        age = list(s.age_steps)
        cost = 0
        for k, (action, row) in enumerate(zip(actions, f.intervals, strict=True)):
            if any(
                new != old[i] and (age[i] < (2 if old[i] else 1) or (new and k == 4))
                for i, new in enumerate(action)
            ):
                break
            age = [age[i] + 1 if old[i] == new else 1 for i, new in enumerate(action)]
            v += 0.25 * (40 * sum(action) - row.demand_m3h)
            power = row.base_kw + sum(a * p for a, p in zip(action, c.powers(), strict=True))
            if power > 36 or not 24 <= v <= 108:
                break
            cost += power * 0.25 * row.price_usd_kwh + 0.01 * sum(
                v > o for v, o in zip(action, old, strict=True)
            )
            old = action
        else:
            if abs(v - 66) <= 5:
                best = min(best, cost)
    plan = solve(c, s, f)
    assert plan.status == "optimal" and plan.audit.objective_usd == pytest.approx(
        best, abs=c.cost_tol_usd
    )


def test_w05_same_service_and_actual_closure():
    c = WaterScenario(horizon_steps=4)
    s = ObservedState.initial(c)
    f = fixture(c, s)
    a, b = [EpisodeResult(name, s, s) for name in ("a", "b")]
    for row in f.intervals:
        a.record(c, row, (1, 0), (1, 0), "simulation", "accepted")
        b.record(c, row, (0, 0), (0, 0), "simulation", "accepted")
    assert compare(c, a, b)["energy_saving_usd"] is None
    rows = fixture(replace(c, horizon_steps=12), a.state).intervals
    for ep in (a, b):
        close_episode(c, ep, rows)
        assert ep.state.on == (0, 0) and ep.state.volume_m3 == 66
        assert len(ep.dispatch) == 16
    assert compare(c, a, b)["status"] == "comparable"


def test_w06_prior_history_and_tail():
    c = WaterScenario(horizon_steps=4, starts_per_24h=1)
    s = ObservedState.initial(c)
    s = replace(s, starts=((s.time - timedelta(hours=23, minutes=45),), ()))
    f = fixture(c, s)
    assert any("rolling_starts" in v for v in audit(c, s, f, [(1, 0)] * 4).violations)
    assert not any(
        "rolling_starts" in v for v in audit(c, s, f, [(0, 0), (1, 0), (1, 0), (0, 0)]).violations
    )
    assert any("tail_duration" in v for v in audit(c, s, f, [(0, 0)] * 3 + [(0, 1)]).violations)
    limited = replace(s, on=(1, 0), age_steps=(1, 2))
    plan = solve(c, limited, f)
    assert plan.valid and plan.actions[0][0] == 1


@pytest.mark.parametrize("config", [{"capacity_kw": 1}, {"demand_m3h_by_hour": (500,) * 24}])
def test_w07_infeasible(config):
    c = WaterScenario(**config)
    r = solve(c, ObservedState.initial(c), fixture(c))
    assert r.status == "infeasible" and not r.valid


@pytest.mark.parametrize(
    "status,want", [(1, "unknown"), (2, "infeasible"), (3, "error"), (4, "error")]
)
def test_w08_raw_status(status, want):
    c = WaterScenario(horizon_steps=4)
    r = solve(
        c,
        ObservedState.initial(c),
        fixture(c),
        adapter=lambda *a, **kw: SimpleNamespace(status=status, message="fixture", x=None),
    )
    assert r.status == want and not r.valid


def test_w08_incumbent_and_bad_vector():
    from scipy.optimize import milp

    c = WaterScenario(horizon_steps=4)

    def limited(*a, **kw):
        r = milp(*a, **kw)
        r.status = 1
        return r

    def bad(*a, **kw):
        r = milp(*a, **kw)
        r.x[6] += 1
        return r

    r = solve(c, ObservedState.initial(c), fixture(c), adapter=limited)
    assert r.status == "feasible_limit" and r.valid
    r = solve(c, ObservedState.initial(c), fixture(c), adapter=bad)
    assert r.status == "error" and not r.valid and "balance_vector" in r.audit.violations


@pytest.mark.parametrize(
    "changes",
    [
        {"seed": True},
        {"capacity_kw": np.nan},
        {"step_minutes": 7},
        {"unknown": 4},
        {"start": "2025-01-01"},
        {"base_kw_by_hour": [2]},
        {"pumps": [{"id": "P", "flow_m3h": 40, "head_m": 30, "efficiency": 0.7}] * 2},
    ],
)
def test_config_rejects(changes):
    with pytest.raises((TypeError, ValueError)):
        WaterScenario.from_dict(changes)
