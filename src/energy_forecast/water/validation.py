"""Rebuild plan physics, economics and switching from the input rows."""

from dataclasses import dataclass
from math import isfinite

from .contracts import Action, ForecastBundle, ObservedState, WaterScenario
from .simulation import advance


@dataclass
class Audit:
    violations: list[str]
    volumes_m3: list[float]
    site_kw: list[float]
    starts: list[int]
    pump_cost_usd: float = 0
    base_cost_usd: float = 0
    start_penalty_usd: float = 0

    @property
    def energy_cost_usd(self) -> float:
        return self.pump_cost_usd + self.base_cost_usd

    @property
    def objective_usd(self) -> float:
        return self.energy_cost_usd + self.start_penalty_usd


def audit(
    c: WaterScenario, s: ObservedState, f: ForecastBundle, actions, *, terminal: bool = True
) -> Audit:
    f.validate(c, s)
    out = Audit([], [s.volume_m3], [], [0, 0])
    if not c.min_m3 - c.volume_tol_m3 <= s.volume_m3 <= c.max_m3 + c.volume_tol_m3:
        out.violations.append("initial_volume")
    if len(actions) != len(f.intervals):
        out.violations.append("length")
        return out
    for k, (raw, row) in enumerate(zip(actions, f.intervals, strict=True)):
        if len(raw) != 2 or any(
            not isfinite(v) or min(abs(v), abs(v - 1)) > c.binary_tol for v in raw
        ):
            out.violations.append(f"{k}:binary")
            return out
        action: Action = tuple(int(round(v)) for v in raw)
        nxt, flow = advance(c, s, row, action)
        errors = list(flow.events)
        if action != nxt.on:
            errors.append("unavailable")
        if flow.unmet_m3 > c.volume_tol_m3 or flow.overflow_m3 > c.volume_tol_m3:
            errors.append("physical_flow")
        if (
            not c.min_m3 + f.reserve_m3 - c.volume_tol_m3
            <= nxt.volume_m3
            <= c.max_m3 - f.reserve_m3 + c.volume_tol_m3
        ):
            errors.append("reserve_band")
        for i, v in enumerate(action):
            required = (c.min_on_minutes if v else c.min_off_minutes) // c.step_minutes
            if terminal and v != s.on[i] and len(actions) - k < required:
                errors.append(f"tail_duration:{i}")
            out.starts[i] += flow.starts[i]
        out.violations.extend(f"{k}:{reason}" for reason in errors)
        out.volumes_m3.append(nxt.volume_m3)
        out.site_kw.append(flow.site_kw)
        out.base_cost_usd += flow.base_cost_usd
        out.pump_cost_usd += flow.pump_cost_usd
        out.start_penalty_usd += flow.start_penalty_usd
        s = nxt
    if terminal and abs(s.volume_m3 - c.target_m3) > c.terminal_tolerance_m3 + c.volume_tol_m3:
        out.violations.append("terminal_volume")
    return out
