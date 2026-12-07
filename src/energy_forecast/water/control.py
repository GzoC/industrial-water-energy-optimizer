"""Issue and consume single-use simulated recommendations at a UTC decision origin."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime

from .comparison import EpisodeResult
from .contracts import Action, ForecastBundle, ObservedState, WaterScenario, profile
from .forecasting import Forecaster
from .optimization import PlanResult, plan_record, solve
from .policies import propose, supervise


def fingerprint(data) -> str:
    return hashlib.sha256(
        json.dumps(
            data, default=str, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Observation:
    measured_at: datetime
    volume_m3: float
    quality: str
    base_kw: float
    available: tuple[bool, bool]


@dataclass(frozen=True)
class Recommendation:
    run_id: str
    plan_id: str
    action_id: str
    issued_at: datetime
    expires_at: datetime
    state_hash: str
    action: Action
    reason: str
    mode: str = "advisory"


@dataclass
class Supervisor:
    last_valid: datetime | None = None
    consumed: set[str] = field(default_factory=set)

    def observe(self, c: WaterScenario, state: ObservedState, reading: Observation) -> str | None:
        if (
            reading.quality != "good"
            or not math.isfinite(reading.volume_m3)
            or not 0 <= reading.volume_m3 <= c.tank_m3
            or not math.isfinite(reading.base_kw)
            or reading.base_kw < 0
        ):
            return "invalid_telemetry"
        if self.last_valid and reading.measured_at <= self.last_valid:
            return "duplicate_or_out_of_order"
        if reading.measured_at != state.time:
            return "stale_or_future_observation"
        self.last_valid = reading.measured_at
        return None

    def consume(
        self, rec: Recommendation, state: ObservedState, reading: Observation, now: datetime
    ) -> tuple[Action | None, str]:
        if rec.action_id in self.consumed:
            return None, "duplicate"
        if not rec.issued_at <= now < rec.expires_at:
            return None, "expired"
        if rec.state_hash != fingerprint((asdict(state), asdict(reading))):
            return None, "state_changed"
        self.consumed.add(rec.action_id)
        return rec.action, "accepted"


def issue(
    c: WaterScenario,
    state: ObservedState,
    reading: Observation,
    run_id: str,
    plan_id: str,
    action: Action,
    reason: str,
) -> Recommendation:
    signature = fingerprint((asdict(state), asdict(reading)))
    key = fingerprint((run_id, plan_id, signature, action, state.time))
    return Recommendation(
        run_id, plan_id, key, state.time, state.time + c.step, signature, action, reason
    )


def decide(
    c: WaterScenario, state: ObservedState, forecast: ForecastBundle, policy: str
) -> tuple[Action | None, PlanResult | None]:
    if policy in ("milp", "reserve"):
        result = solve(c, state, forecast)
        return (result.actions[0] if result.valid else None), result
    return propose(c, state, forecast.intervals[0], policy), None


PERTURBATIONS = (
    "nominal",
    "flat",
    "underestimate",
    "spike",
    "pump_trip",
    "base_spike",
    "leak",
    "stale_sensor",
    "local_sensor_failure",
    "solver_limit",
)


def operate(
    c: WaterScenario,
    forecaster: Forecaster,
    start: int,
    steps: int,
    policy: str,
    *,
    model: str | None = None,
    case: str = "nominal",
    error_factor: float | None = None,
    run_id: str = "simulation",
    external_sensor: Callable[[Observation], Observation] | None = None,
    local_sensor: Callable[[Observation], Observation] | None = None,
) -> EpisodeResult:
    if case not in PERTURBATIONS:
        raise ValueError("Perturbación desconocida")
    h = forecaster.history
    if steps < 1 or start + steps > len(h.times):
        raise ValueError("Episodio fuera de los datos disponibles")
    forecaster.check_operational_origin(start)
    episode_demand = h.demand[: start + steps].copy()
    s = ObservedState.initial(c, h.times[start].to_pydatetime())
    ep = EpisodeResult(policy, s, s)
    supervisor = Supervisor()
    model = model or forecaster.selected

    def realized_demand(position: int) -> float:
        in_spike = steps // 2 <= position < min(steps, steps // 2 + 4)
        return float(h.demand[start + position]) + (30 if case == "spike" and in_spike else 0)

    local_supervisor = Supervisor()
    for offset in range(steps):
        idx = start + offset
        s = ep.state
        active = steps // 2 <= offset < steps // 2 + 4
        observed_base = float(h.base[idx]) + (8 if case == "base_spike" and active else 0)
        known_available = (
            (False, True)
            if case == "pump_trip" and active and offset != steps // 2
            else profile(c, s.time).available
        )
        reading = Observation(s.time, s.volume_m3, "good", observed_base, known_available)
        local_reading = local_sensor(reading) if local_sensor else reading
        reading = external_sensor(reading) if external_sensor else reading
        if active and case in ("stale_sensor", "local_sensor_failure"):
            reading = replace(reading, measured_at=s.time - c.step)
        fault = supervisor.observe(c, s, reading)
        observed = replace(s, volume_m3=reading.volume_m3, quality=reading.quality)
        forecast = (
            forecaster.predict(idx, model, observed_demand=episode_demand[:idx])
            if fault is None
            else ForecastBundle(s.time, s.time, (profile(c, s.time),), "local-announced-profile")
        )
        rows = list(forecast.intervals)
        # Retrospective sensitivity is a separate experiment, never a deployed predictor.
        if case == "underestimate":
            rows = [replace(r, demand_m3h=0.8 * r.demand_m3h) for r in rows]
        reference_model = forecast.model
        if error_factor is not None and fault is None:
            if idx + len(rows) > len(h.times):
                raise ValueError("Oráculo fuera de los datos retenidos")
            rows = [
                replace(
                    r,
                    demand_m3h=max(
                        0,
                        realized_demand(offset + k)
                        + error_factor * (r.demand_m3h - realized_demand(offset + k)),
                    ),
                )
                for k, r in enumerate(rows)
            ]
            forecast = replace(forecast, model=f"retrospective-error-factor-{error_factor:g}")
        if case == "flat":
            rows = [replace(r, price_usd_kwh=0.14) for r in rows]
        first = rows[0]
        actual = replace(
            first,
            demand_m3h=realized_demand(offset),
            base_kw=observed_base,
            loss_m3h=c.loss_m3h + (8 if case == "leak" and active else 0),
        )
        # Trip occurs after first dispatch, then becomes visible while the equipment is down.
        if case == "pump_trip" and active:
            actual = replace(actual, available=(False, True))
        if fault is None:
            rows[0] = replace(first, base_kw=reading.base_kw, available=reading.available)
        forecast = replace(
            forecast,
            intervals=tuple(rows),
            reserve_m3=forecaster.reserves[model] if policy == "reserve" else 0,
        )
        plan_id = f"{run_id}/{policy}/{idx}"
        proposed = None
        rec = None
        mode = "simulation"
        if fault is None:
            if case == "solver_limit" and active and policy in ("milp", "reserve"):
                result = PlanResult(
                    "unknown", "Presupuesto agotado (inyección de fallo declarada)", 0
                )
            else:
                proposed, result = decide(c, observed, forecast, policy)
            if result is not None:
                ep.plans.append(
                    dict(
                        plan_record(result, forecast, plan_id, observed),
                        reference_model=reference_model,
                        error_factor=error_factor,
                    )
                )
                if not result.valid:
                    fault = "solver_" + result.status
            if proposed is not None:
                action, reason = supervise(c, observed, rows[0], proposed)
                if action is not None:
                    rec = issue(c, observed, reading, run_id, plan_id, action, reason)
                    effective, receipt = supervisor.consume(rec, observed, reading, s.time)
                    if receipt != "accepted":
                        fault = receipt
                else:
                    fault = reason
        if fault is not None:
            ep.events.append(
                {"time": s.time.isoformat(), "event": "external_blocked", "reason": fault}
            )
            if (case == "local_sensor_failure" and active) or local_supervisor.observe(
                c, s, local_reading
            ) is not None:
                effective = None
            else:
                local = replace(
                    profile(c, s.time),
                    base_kw=local_reading.base_kw,
                    available=local_reading.available,
                )
                local_state = replace(s, volume_m3=local_reading.volume_m3)
                local_proposal = propose(c, local_state, local, "level")
                effective, local_reason = supervise(c, local_state, local, local_proposal)
                if local_reason != "accepted":
                    ep.events.append(
                        {
                            "time": s.time.isoformat(),
                            "event": "local_supervisor",
                            "reason": local_reason,
                        }
                    )
            reason = fault
            mode = "degraded"
            if effective is None:
                ep.blocked_steps = steps - offset
                ep.events.append(
                    {
                        "time": s.time.isoformat(),
                        "event": "blocked",
                        "remaining_steps": ep.blocked_steps,
                    }
                )
                break
        ep.record(
            c,
            actual,
            proposed,
            effective,
            mode,
            reason,
            observed_volume_m3=reading.volume_m3 if math.isfinite(reading.volume_m3) else None,
            observed_at=reading.measured_at.isoformat(),
            observation_quality=reading.quality,
            observation_status="valid"
            if forecast.model != "local-announced-profile"
            else "rejected",
            physical_volume_m3=s.volume_m3,
            announced_available=local_reading.available
            if mode == "degraded"
            else reading.available,
            local_volume_m3=local_reading.volume_m3 if mode == "degraded" else None,
            decision_source="local_level" if mode == "degraded" else policy,
            observed_base_kw=reading.base_kw if math.isfinite(reading.base_kw) else None,
            forecast_model=forecast.model,
            forecast_m3h=rows[0].demand_m3h
            if forecast.model != "local-announced-profile"
            else None,
            forecast_next_m3=(
                observed.volume_m3
                + c.hours
                * (
                    sum(p.flow_m3h * a for p, a in zip(c.pumps, effective, strict=True))
                    - rows[0].demand_m3h
                    - rows[0].loss_m3h
                )
            )
            if forecast.model != "local-announced-profile"
            else None,
            recommendation=asdict(rec) if rec else None,
            plan_id=plan_id,
        )
        episode_demand[idx] = actual.demand_m3h
    ep.attribute_fixed()
    return ep
