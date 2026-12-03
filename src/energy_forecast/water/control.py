"""Issue and consume single-use simulated recommendations at a UTC decision origin."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime

from .comparison import EpisodeResult
from .contracts import Action, ForecastBundle, ObservedState, WaterScenario, profile
from .forecasting import Forecaster
from .optimization import PlanResult, solve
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


def plan_record(result: PlanResult, forecast: ForecastBundle, plan_id: str) -> dict:
    rows = forecast.intervals
    return {
        "plan_id": plan_id,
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
) -> EpisodeResult:
    if case not in PERTURBATIONS:
        raise ValueError("Perturbación desconocida")
    h = forecaster.history
    if steps < 1 or start + steps > len(h.times):
        raise ValueError("Episodio fuera de los datos disponibles")
    s = ObservedState.initial(c, h.times[start].to_pydatetime())
    ep = EpisodeResult(policy, s, s)
    supervisor = Supervisor()
    model = model or forecaster.selected
    for offset in range(steps):
        idx = start + offset
        s = ep.state
        forecast = forecaster.predict(idx, model)
        rows = list(forecast.intervals)
        # Retrospective sensitivity is a separate experiment, never a deployed predictor.
        if error_factor is not None:
            if idx + len(rows) > len(h.times):
                raise ValueError("Oráculo fuera de los datos retenidos")
            rows = [
                replace(
                    r,
                    demand_m3h=max(
                        0,
                        float(h.demand[idx + k])
                        + error_factor * (r.demand_m3h - float(h.demand[idx + k])),
                    ),
                )
                for k, r in enumerate(rows)
            ]
            forecast = replace(forecast, model=f"retrospective-error-factor-{error_factor:g}")
        if case == "underestimate":
            rows = [replace(r, demand_m3h=0.8 * r.demand_m3h) for r in rows]
        if case == "flat":
            rows = [replace(r, price_usd_kwh=0.14) for r in rows]
        first = rows[0]
        active = steps // 2 <= offset < steps // 2 + 4
        actual = replace(
            first,
            demand_m3h=float(h.demand[idx]) + (30 if case == "spike" and active else 0),
            base_kw=float(h.base[idx]) + (8 if case == "base_spike" and active else 0),
            loss_m3h=c.loss_m3h + (8 if case == "leak" and active else 0),
        )
        # Trip occurs after first dispatch, then becomes visible while the equipment is down.
        if case == "pump_trip" and active:
            actual = replace(actual, available=(False, True))
        known_available = actual.available if offset != steps // 2 else (True, True)
        reading = Observation(s.time, s.volume_m3, "good", actual.base_kw, known_available)
        if active and case in ("stale_sensor", "local_sensor_failure"):
            reading = replace(reading, measured_at=s.time - c.step)
        fault = supervisor.observe(c, s, reading)
        rows[0] = replace(first, base_kw=reading.base_kw, available=known_available)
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
                proposed, result = decide(c, s, forecast, policy)
            if result is not None:
                ep.plans.append(plan_record(result, forecast, plan_id))
                if not result.valid:
                    fault = "solver_" + result.status
            if proposed is not None:
                action, reason = supervise(c, s, rows[0], proposed)
                if action is not None:
                    rec = issue(c, s, reading, run_id, plan_id, action, reason)
                    effective, receipt = supervisor.consume(rec, s, reading, s.time)
                    if receipt != "accepted":
                        fault = receipt
                else:
                    fault = reason
        if fault is not None:
            ep.events.append(
                {"time": s.time.isoformat(), "event": "external_blocked", "reason": fault}
            )
            if case == "local_sensor_failure" and active:
                effective = None
            else:
                local = replace(
                    profile(c, s.time), base_kw=actual.base_kw, available=known_available
                )
                local_proposal = propose(c, s, local, "level")
                effective, local_reason = supervise(c, s, local, local_proposal)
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
            forecast_m3h=rows[0].demand_m3h,
            forecast_next_m3=s.volume_m3
            + c.hours
            * (
                sum(p.flow_m3h * a for p, a in zip(c.pumps, effective, strict=True))
                - rows[0].demand_m3h
                - rows[0].loss_m3h
            ),
            recommendation=asdict(rec) if rec else None,
            plan_id=plan_id,
        )
    if policy == "fixed" and any(r["effective"] != r["proposed"] for r in ep.dispatch):
        ep.policy = "fixed_with_overrides"
    return ep
