"""Sparse HiGHS MILP. The inventory coordinate is cumulative pumped volume."""

from dataclasses import asdict, dataclass, field
from datetime import timedelta
from math import ceil, floor, isfinite
from time import perf_counter

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .contracts import Action, ForecastBundle, ObservedState, WaterScenario
from .validation import Audit, audit


@dataclass
class PlanResult:
    status: str
    reason: str
    elapsed_s: float
    raw_status: int | None = None
    gap: float | None = None
    dual_bound_usd: float | None = None
    actions: list[Action] = field(default_factory=list)
    audit: Audit | None = None

    diagnostic: dict = field(default_factory=dict)
    highs_invoked: bool = False

    @property
    def valid(self) -> bool:
        return self.audit is not None and not self.audit.violations and bool(self.actions)


class Rows:
    def __init__(self):
        self.row = []
        self.col = []
        self.data = []
        self.lower = []
        self.upper = []

    def add(self, terms, low=-np.inf, high=np.inf):
        for col, value in terms:
            self.row.append(len(self.lower))
            self.col.append(col)
            self.data.append(value)
        self.lower.append(low)
        self.upper.append(high)

    def constraint(self, width: int) -> LinearConstraint:
        mat = coo_matrix((self.data, (self.row, self.col)), shape=(len(self.lower), width)).tocsc()
        return LinearConstraint(mat, self.lower, self.upper)


def solve(
    c: WaterScenario, state: ObservedState, f: ForecastBundle, *, adapter=milp, finish_off=False
) -> PlanResult:
    start = perf_counter()
    f.validate(c, state)
    n = len(f.intervals)
    width = 7 * n + 1
    # Per interval: two run, two start, two stop, cumulative pumped m³; final fixed cost offset.
    lo = np.zeros(width)
    hi = np.ones(width)
    integ = np.ones(width, dtype=int)
    cost = np.zeros(width)
    rows = Rows()
    draws = []
    cumulative_draw = 0.0
    per_step = [p.flow_m3h * c.hours for p in c.pumps]
    window = 1440 // c.step_minutes

    def reject(code: str, interval: int, **magnitudes) -> PlanResult:
        return PlanResult(
            "infeasible",
            code,
            perf_counter() - start,
            diagnostic={"code": code, "interval": interval, **magnitudes},
        )

    if not c.min_m3 - c.volume_tol_m3 <= state.volume_m3 <= c.max_m3 + c.volume_tol_m3:
        return reject("initial_volume", 0, volume_m3=state.volume_m3, band_m3=[c.min_m3, c.max_m3])
    for k, row in enumerate(f.intervals):
        b = 7 * k
        cumulative_draw += c.hours * (row.demand_m3h + row.loss_m3h)
        draws.append(cumulative_draw)
        floor_v = c.min_m3 + f.reserve_m3
        ceil_v = c.max_m3 - f.reserve_m3
        if row.base_kw > row.capacity_kw + c.power_tol_kw:
            return reject("base_capacity", k, base_kw=row.base_kw, capacity_kw=row.capacity_kw)
        if floor_v > ceil_v:
            return reject(
                "empty_reserve_band", k, band_m3=[floor_v, ceil_v], reserve_m3=f.reserve_m3
            )
        if k == n - 1:
            floor_v = max(floor_v, c.target_m3 - c.terminal_tolerance_m3)
            ceil_v = min(ceil_v, c.target_m3 + c.terminal_tolerance_m3)
        low = floor_v - state.volume_m3 + cumulative_draw
        high = ceil_v - state.volume_m3 + cumulative_draw
        if per_step[0] == per_step[1]:
            # Exactly attainable lattice tightens the relaxation without changing feasible schedules.
            unit = per_step[0]
            low = unit * ceil((low - c.volume_tol_m3) / unit)
            high = unit * floor((high + c.volume_tol_m3) / unit)
        if high < max(0, low):
            details = {
                "band_m3": [floor_v, ceil_v],
                "initial_volume_m3": state.volume_m3,
                "cumulative_draw_m3": cumulative_draw,
            }
            code = "inventory_band"
            if k == n - 1 and per_step[0] == per_step[1] and floor_v <= ceil_v:
                code = "terminal_lattice"
                origin = state.volume_m3 - cumulative_draw
                center = (c.target_m3 - origin) / unit
                details.update(
                    increment_m3=unit,
                    candidates_m3=[
                        origin + unit * max(0, j) for j in (floor(center), ceil(center))
                    ],
                )
            return reject(code, k, **details)
        lo[b + 6] = max(0, low)
        hi[b + 6] = high
        integ[b + 6] = 0
        balance = [(b + 6, 1), (b, -per_step[0]), (b + 1, -per_step[1])]
        if k:
            balance.append((b - 1, -1))
        rows.add(balance, 0, 0)
        rows.add([(b + i, p) for i, p in enumerate(c.powers())], high=row.capacity_kw - row.base_kw)
        cost[-1] += row.base_kw * c.hours * row.price_usd_kwh
        for i, power in enumerate(c.powers()):
            u, y, z = b + i, b + 2 + i, b + 4 + i
            hi[u] = int(row.available[i] and not (finish_off and k == n - 1))
            cost[u] = power * c.hours * row.price_usd_kwh
            cost[y] = c.start_penalty_usd
            old = state.on[i] if k == 0 else 0
            transition = [(u, 1), (y, -1), (z, 1)]
            if k:
                transition.append((u - 7, -1))
            rows.add(transition, old, old)
            rows.add([(y, 1), (z, 1)], high=1)
            # Convex-hull bounds also pin down starts/stops independently of their prices.
            rows.add([(y, 1), (u, -1)], high=0)
            rows.add([(z, 1), (u, 1)], high=1)
            for switch, duration, new in ((y, c.min_on_minutes, 1), (z, c.min_off_minutes, 0)):
                length = duration // c.step_minutes
                if k + length > n:
                    hi[switch] = 0
                else:
                    for j in range(1, length):
                        sign = 1 if new else -1
                        rows.add([(switch, 1), (u + 7 * j, -sign)], high=1 - new)
            pending = (
                c.min_on_minutes if state.on[i] else c.min_off_minutes
            ) // c.step_minutes - state.age_steps[i]
            if k < pending:
                rows.add([(u, 1)], state.on[i], state.on[i])
            prior = sum(t > row.time - timedelta(hours=24) for t in state.starts[i])
            rows.add(
                [(7 * j + 2 + i, 1) for j in range(max(0, k - window + 1), k + 1)],
                high=c.starts_per_24h - prior,
            )
    lo[-1] = hi[-1] = 1
    integ[-1] = 0
    try:
        raw = adapter(
            cost,
            integrality=integ,
            bounds=Bounds(lo, hi),
            constraints=rows.constraint(width),
            options={"time_limit": c.solver_seconds, "mip_rel_gap": c.relative_gap},
        )
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        return PlanResult("error", str(exc), perf_counter() - start, highs_invoked=True)

    def numeric(name):
        value = getattr(raw, name, None)
        return float(value) if value is not None and isfinite(value) else None

    result = PlanResult(
        {1: "unknown", 2: "infeasible"}.get(raw.status, "error"),
        str(raw.message),
        perf_counter() - start,
        int(raw.status),
        numeric("mip_gap"),
        numeric("mip_dual_bound"),
    )
    result.highs_invoked = True
    if raw.status == 2:
        result.diagnostic = {"code": "solver_infeasible"}
    if raw.status not in (0, 1) or raw.x is None:
        return result
    x = np.asarray(raw.x)
    if x.shape != (width,) or not np.isfinite(x).all():
        result.reason += "; vector inválido"
        return result
    block = x[:-1].reshape(n, 7)
    check = audit(c, state, f, block[:, :2])
    if not check.violations:
        u = np.rint(block[:, :2]).astype(int)
        diff = np.diff(np.vstack((state.on, u)), axis=0)
        if (
            np.max(np.abs(block[:, 2:4] - np.maximum(0, diff))) > c.binary_tol
            or np.max(np.abs(block[:, 4:6] - np.maximum(0, -diff))) > c.binary_tol
        ):
            check.violations.append("transition_vector")
        if (
            np.max(np.abs(state.volume_m3 + block[:, 6] - draws - check.volumes_m3[1:]))
            > c.volume_tol_m3
        ):
            check.violations.append("balance_vector")
        if (
            numeric("fun") is None
            or abs(raw.fun - check.objective_usd) > c.cost_tol_usd
            or abs(x[-1] - 1) > c.binary_tol
        ):
            check.violations.append("objective_vector")
        if finish_off and u[-1].any():
            check.violations.append("terminal_pumps")
    result.audit = check
    if check.violations:
        result.reason += "; " + ", ".join(check.violations)
        return result
    if raw.status == 0 and (result.gap is None or result.gap > c.relative_gap + 1e-12):
        result.reason += "; gap sin certificar"
        return result
    result.status = "optimal" if raw.status == 0 else "feasible_limit"
    result.actions = [tuple(map(int, row)) for row in u]
    return result


def plan_record(
    result: PlanResult, forecast: ForecastBundle, plan_id: str, state: ObservedState
) -> dict:
    rows = forecast.intervals
    return {
        "plan_id": plan_id,
        "initial_state": asdict(state),
        "schema_revision": "R02",
        "phase": "closure" if forecast.model == "common-announced-closure" else "episode",
        "forecast_source": (
            "announced_closure"
            if forecast.model == "common-announced-closure"
            else "retrospective_demand"
            if forecast.model.startswith("retrospective-")
            else "known_fixture"
            if forecast.model.startswith("fixture-")
            else "operational_forecast"
        ),
        "issued_at": forecast.issued_at.isoformat(),
        "cutoff": forecast.cutoff.isoformat(),
        "model": forecast.model,
        "target_time": [r.time.isoformat() for r in rows],
        "horizon_step": list(range(1, len(rows) + 1)),
        "demand_m3h": [r.demand_m3h for r in rows],
        "base_kw": [r.base_kw for r in rows],
        "price_usd_kwh": [r.price_usd_kwh for r in rows],
        "capacity_kw": [r.capacity_kw for r in rows],
        "loss_m3h": [r.loss_m3h for r in rows],
        "available": [r.available for r in rows],
        "reserve_m3": forecast.reserve_m3,
        "validated": result.valid,
        **asdict(result),
        "objective_usd": result.audit.objective_usd if result.valid else None,
    }
