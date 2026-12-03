"""Physical transition, including explicit water shortfalls and forced trips."""

from dataclasses import dataclass
from datetime import timedelta

from .contracts import Action, Interval, ObservedState, WaterScenario


def recent_starts(state: ObservedState, i: int, time) -> tuple:
    return tuple(t for t in state.starts[i] if t > time - timedelta(hours=24))


def switching_errors(
    c: WaterScenario, s: ObservedState, row: Interval, action: Action
) -> list[str]:
    errors = []
    for i, (old, new) in enumerate(zip(s.on, action, strict=True)):
        if new and not row.available[i]:
            errors.append(f"unavailable:{c.pumps[i].id}")
        if old != new:
            minimum = c.min_on_minutes if old else c.min_off_minutes
            if s.age_steps[i] * c.step_minutes < minimum:
                errors.append(f"minimum_duration:{c.pumps[i].id}")
            if new and len(recent_starts(s, i, row.time)) >= c.starts_per_24h:
                errors.append(f"rolling_starts:{c.pumps[i].id}")
    return errors


@dataclass(frozen=True)
class Flow:
    pumped_m3: float
    required_m3: float
    served_m3: float
    unmet_m3: float
    loss_m3: float
    overflow_m3: float
    site_kw: float
    pump_kwh: float
    base_cost_usd: float
    pump_cost_usd: float
    start_penalty_usd: float
    starts: Action
    events: tuple[str, ...]


def advance(
    c: WaterScenario, s: ObservedState, row: Interval, command: Action
) -> tuple[ObservedState, Flow]:
    if (
        s.time != row.time
        or len(command) != 2
        or any(type(v) is not int or v not in (0, 1) for v in command)
    ):
        raise ValueError("Acción o intervalo inválido")
    action = tuple(int(bool(v) and row.available[i]) for i, v in enumerate(command))
    events = [
        f"trip:{p.id}"
        for i, p in enumerate(c.pumps)
        if not row.available[i] and (s.on[i] or command[i])
    ]
    events.extend(switching_errors(c, s, row, action))
    pumped = sum(p.flow_m3h * v for p, v in zip(c.pumps, action, strict=True)) * c.hours
    required = row.demand_m3h * c.hours
    # A physical leak can only draw water actually present. Remaining water serves demand.
    available = s.volume_m3 + pumped
    loss = min(available, row.loss_m3h * c.hours)
    served = min(required, available - loss)
    raw = available - loss - served
    overflow = max(0.0, raw - c.tank_m3)
    volume = raw - overflow
    pump_kw = sum(p * v for p, v in zip(c.powers(), action, strict=True))
    site = row.base_kw + pump_kw
    if not c.min_m3 - c.volume_tol_m3 <= volume <= c.max_m3 + c.volume_tol_m3:
        events.append("operating_volume")
    if site > row.capacity_kw + c.power_tol_kw:
        events.append("site_capacity")
    starts = tuple(int(new and not old) for old, new in zip(s.on, action, strict=True))
    age = tuple(s.age_steps[i] + 1 if s.on[i] == v else 1 for i, v in enumerate(action))
    history = tuple(
        recent_starts(s, i, row.time) + ((row.time,) if v else ()) for i, v in enumerate(starts)
    )
    state = ObservedState(row.time + c.step, volume, action, age, history)
    flow = Flow(
        pumped,
        required,
        served,
        required - served,
        loss,
        overflow,
        site,
        pump_kw * c.hours,
        row.base_kw * c.hours * row.price_usd_kwh,
        pump_kw * c.hours * row.price_usd_kwh,
        sum(starts) * c.start_penalty_usd,
        starts,
        tuple(events),
    )
    return state, flow
