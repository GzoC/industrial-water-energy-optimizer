"""Apply a common physical closure and gate all claims of savings."""

from dataclasses import dataclass, field
from uuid import uuid4

from .contracts import ForecastBundle, Interval, ObservedState, WaterScenario
from .optimization import plan_record, solve
from .simulation import advance


@dataclass
class EpisodeResult:
    policy: str
    initial: ObservedState
    state: ObservedState
    dispatch: list[dict] = field(default_factory=list)
    plans: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    blocked_steps: int = 0
    closure: str = "pending"

    def record(self, c, actual, proposal, action, mode, reason, phase="episode", **metadata):
        from dataclasses import asdict

        prior = self.state
        self.state, flow = advance(c, prior, actual, action)
        self.dispatch.append(
            {
                "time": prior.time.isoformat(),
                "phase": phase,
                "mode": mode,
                "reason": reason,
                "proposed": proposal,
                "command": action,
                "effective": self.state.on,
                "initial_m3": prior.volume_m3,
                "final_m3": self.state.volume_m3,
                "price_usd_kwh": actual.price_usd_kwh,
                "actual_demand_m3h": actual.demand_m3h,
                "actual_base_kw": actual.base_kw,
                "capacity_kw": actual.capacity_kw,
                "available": actual.available,
                "announced_available": actual.available,
                "age_steps_after": self.state.age_steps,
                "rolling_starts_after": [len(h) for h in self.state.starts],
                "loss_requested_m3": actual.loss_m3h * c.hours,
                **asdict(flow),
                **metadata,
            }
        )
        for event in flow.events:
            self.events.append({"time": prior.time.isoformat(), "event": event})
        if reason != "accepted":
            self.events.append({"time": prior.time.isoformat(), "event": reason, "mode": mode})

    def attribute_fixed(self):
        if self.policy == "fixed" and (
            self.blocked_steps
            or any(
                r["proposed"] != r["effective"] for r in self.dispatch if r["phase"] == "episode"
            )
        ):
            self.policy = "fixed_with_overrides"

    def summary(self, c: WaterScenario) -> dict:
        rows = self.dispatch
        totals = {
            key: sum(row[key] for row in rows)
            for key in (
                "required_m3",
                "served_m3",
                "unmet_m3",
                "overflow_m3",
                "loss_m3",
                "pumped_m3",
                "pump_kwh",
                "base_cost_usd",
                "pump_cost_usd",
                "start_penalty_usd",
            )
        }
        total = totals["pump_cost_usd"] + totals["base_cost_usd"]
        served = totals["served_m3"]
        service = [r for r in rows if r["phase"] == "episode"]
        plans = [p for p in self.plans if p["phase"] == "episode"]
        phase_totals = {}
        for phase in ("episode", "closure"):
            part = [r for r in rows if r["phase"] == phase]
            electricity = sum(r["base_cost_usd"] + r["pump_cost_usd"] for r in part)
            phase_totals[phase] = {
                "energy_cost_usd": electricity,
                "objective_usd": electricity + sum(r["start_penalty_usd"] for r in part),
                "pump_kwh": sum(r["pump_kwh"] for r in part),
                "site_kwh": sum(r["site_kw"] * c.hours for r in part),
                "served_m3": sum(r["served_m3"] for r in part),
                "final_m3": part[-1]["final_m3"] if part else None,
                "prices_usd_kwh": sorted({r["price_usd_kwh"] for r in part}),
            }
        fallback = sum(r["mode"] == "degraded" for r in service)
        return dict(
            totals,
            phase_totals=phase_totals,
            planned_steps=len(service) + self.blocked_steps,
            attempted_steps=len(service) + int(bool(self.blocked_steps)),
            executed_steps=len(service),
            advisor_accepted=sum(
                r["mode"] != "degraded" and r["reason"] == "accepted" for r in service
            ),
            advisor_overrides=sum(
                r["mode"] != "degraded" and r["reason"] != "accepted" for r in service
            ),
            valid_service_plans=sum(p["validated"] for p in plans),
            service_plans=len(plans),
            precheck_rejections=sum(
                p["status"] == "infeasible" and not p["highs_invoked"] for p in plans
            ),
            highs_calls=sum(p["highs_invoked"] for p in plans),
            solver_limits=sum(
                p["raw_status"] == 1 or (p["status"] == "unknown" and not p["highs_invoked"])
                for p in plans
            ),
            requested_policy="fixed" if self.policy == "fixed_with_overrides" else self.policy,
            executed_policy=self.policy + "+local_level" if fallback else self.policy,
            policy=self.policy,
            energy_cost_usd=total,
            objective_usd=total + totals["start_penalty_usd"],
            pump_kwh_per_served_m3=totals["pump_kwh"] / served if served else None,
            usd_per_served_m3=total / served if served else None,
            peak_site_kw=max((r["site_kw"] for r in rows), default=None),
            starts=[sum(r["starts"][i] for r in rows) for i in range(2)],
            duration_steps=len(rows),
            blocked_steps=self.blocked_steps,
            minutes_without_decision=self.blocked_steps * c.step_minutes,
            initial_m3=self.initial.volume_m3,
            final_m3=self.state.volume_m3,
            inventory_change_m3=self.state.volume_m3 - self.initial.volume_m3,
            terminal_on=self.state.on,
            closure=self.closure,
            violations=sum(bool(r["events"]) for r in rows),
            overrides=sum(r["proposed"] != r["effective"] for r in rows),
            degraded_steps=sum(r["mode"] == "degraded" for r in rows),
        )


def close_episode(c: WaterScenario, episode: EpisodeResult, rows: tuple[Interval, ...]) -> None:
    # All policies receive the same reserved, announced closure service profile and horizon.
    s = episode.state
    if not rows or rows[0].time != s.time or episode.blocked_steps:
        episode.closure = "incomplete"
        return
    f = ForecastBundle(s.time, s.time, rows, "common-announced-closure")
    result = solve(c, s, f, finish_off=True)
    plan_id = "closure/" + uuid4().hex
    episode.plans.append(plan_record(result, f, plan_id, s))
    episode.closure = result.status
    if result.valid:
        for row, action in zip(rows, result.actions, strict=True):
            episode.record(
                c, row, action, action, "simulation", "accepted", "closure", plan_id=plan_id
            )


def sensitivity_summary(rows: list[dict]) -> dict:
    comparable = [r for r in rows if r["status"] == "comparable"]
    adverse = [r["factor"] for r in comparable if r["energy_saving_usd"] <= 0]
    first = min(adverse) if adverse else None
    if not comparable:
        state = "no_comparable_pairs"
        message = "Ningún par comparable. El umbral económico queda sin identificar."
    elif first is None:
        state = "no_observed_loss"
        message = "Todos los pares comparables favorecieron a la candidata ejecutada. El umbral económico queda sin identificar."
    else:
        state = "observed_nonbeneficial_factor"
        message = f"Primer factor ensayado con diferencia eléctrica nula o desfavorable: {first:g}. Los puntos individuales delimitan la observación."
    return {
        "status": state,
        "tested": len(rows),
        "comparable": len(comparable),
        "first_observed_nonbeneficial_factor": first,
        "description": f"{len(comparable)}/{len(rows)} factores comparables. {message}",
    }


def compare(c: WaterScenario, left: EpisodeResult, right: EpisodeResult) -> dict:
    a, b = left.summary(c), right.summary(c)
    reasons = []
    if (
        left.initial != right.initial
        or left.state.time != right.state.time
        or a["duration_steps"] != b["duration_steps"]
    ):
        reasons.append("different_horizon_or_start")
    if any(r["closure"] not in ("optimal", "feasible_limit", "fixture") for r in (a, b)):
        reasons.append("incomplete_closure")
    if any(
        r["blocked_steps"]
        or r["violations"]
        or r["unmet_m3"] > c.volume_tol_m3
        or r["overflow_m3"] > c.volume_tol_m3
        for r in (a, b)
    ):
        reasons.append("service_or_constraints")
    if (
        any(
            abs(r["final_m3"] - c.target_m3) > c.terminal_tolerance_m3 + c.volume_tol_m3
            for r in (a, b)
        )
        or abs(a["final_m3"] - b["final_m3"]) > c.terminal_tolerance_m3 + c.volume_tol_m3
        or a["terminal_on"] != b["terminal_on"]
    ):
        reasons.append("terminal_inventory_or_pumps")
    inputs = (
        "time",
        "phase",
        "required_m3",
        "loss_requested_m3",
        "price_usd_kwh",
        "actual_base_kw",
        "capacity_kw",
        "available",
    )
    if any(
        any(x[key] != y[key] for key in inputs)
        for x, y in zip(left.dispatch, right.dispatch, strict=False)
    ):
        reasons.append("different_exogenous_inputs")
    if abs(a["loss_m3"] - b["loss_m3"]) > c.volume_tol_m3:
        reasons.append("different_losses")
    return {
        "reference": left.policy,
        "reference_requested": a["requested_policy"],
        "candidate_requested": b["requested_policy"],
        "reference_fallback_steps": a["degraded_steps"],
        "candidate_fallback_steps": b["degraded_steps"],
        "reference_executed": a["executed_policy"],
        "candidate_executed": b["executed_policy"],
        "candidate": right.policy,
        "status": "not_comparable" if reasons else "comparable",
        "reasons": reasons,
        "raw_costs_usd": [a["energy_cost_usd"], b["energy_cost_usd"]],
        "energy_saving_usd": None if reasons else a["energy_cost_usd"] - b["energy_cost_usd"],
    }
