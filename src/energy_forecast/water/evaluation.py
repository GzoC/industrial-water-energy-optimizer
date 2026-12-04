from __future__ import annotations

from dataclasses import replace
from time import perf_counter

from .comparison import EpisodeResult, close_episode, compare
from .contracts import ObservedState, WaterScenario, fixture, profile
from .control import operate
from .forecasting import Forecaster
from .optimization import plan_record, solve
from .policies import propose, supervise
from .reporting import Run

POLICIES = ("fixed", "level", "tariff", "milp", "reserve")


def closure(c: WaterScenario, start):
    # A separate synthetic continuation reserved for closure, announced to all policies.
    return tuple(profile(c, start + k * c.step) for k in range(max(2, 240 // c.step_minutes)))


def deterministic(run: Run, c: WaterScenario) -> dict:
    s = ObservedState.initial(c)
    f = fixture(c, s)
    plan = solve(c, s, f)
    known = plan_record(plan, f, run.id + "/known", s)
    if not plan.valid:
        run.add_plan(known, {"experiment": "known_fixture", "policy": "milp"})
    episodes = {}
    for name in ("fixed", "level", "tariff", "milp"):
        ep = EpisodeResult(name, s, s)
        if name == "milp" and not plan.valid:
            continue
        if name == "milp":
            ep.plans.append(known)
        for k, row in enumerate(f.intervals):
            proposal = plan.actions[k] if name == "milp" else propose(c, ep.state, row, name)
            effective, reason = supervise(c, ep.state, row, proposal)
            if effective is None:
                ep.blocked_steps = len(f.intervals) - k
                break
            ep.record(
                c,
                row,
                proposal,
                effective,
                "simulation",
                reason,
                plan_id=known["plan_id"] if name == "milp" else None,
            )
        ep.attribute_fixed()
        fixture_summary = ep.summary(c)
        close_episode(c, ep, closure(c, s.time + len(f.intervals) * c.step))
        episodes[name] = ep
        run.episode(
            ep,
            {
                "experiment": "known_fixture",
                "case": "nominal",
                "fixture_final_m3": fixture_summary["final_m3"],
                "fixture_cost_usd": fixture_summary["energy_cost_usd"],
            },
        )
    if "milp" in episodes:
        for ref in ("fixed", "tariff"):
            run.comparisons.append(
                dict(
                    compare(c, episodes[ref], episodes["milp"]),
                    experiment="known_fixture",
                    case="nominal",
                )
            )
    return {
        "status": plan.status,
        "reason": plan.reason,
        "valid": plan.valid,
        "gap": plan.gap,
        "objective_usd": plan.audit.objective_usd if plan.valid else None,
    }


def benchmark(run: Run, c: WaterScenario, fc: Forecaster, *, global_seconds: float = 14400) -> dict:
    day = fc.history.day
    test_start = 108 * day
    comparisons = []

    def group(names, offset, steps, case, experiment, models=None, factors=None):
        if perf_counter() - run.start >= global_seconds:
            return False
        eps = []
        for key, name in enumerate(names):
            model = models[key] if models else fc.selected
            factor = factors[key] if factors else None
            labels = {
                "seed": c.seed,
                "day": offset + 1,
                "case": case,
                "experiment": experiment,
                "experimental_model": model,
                "factor": factor,
            }
            start = test_start + offset * day
            ep = operate(
                c,
                fc,
                start,
                steps,
                name,
                model=model,
                case=case,
                error_factor=factor,
                run_id=f"{run.id}/{experiment}/{case}/{offset}/{model}/{factor}",
            )
            close_episode(
                c, ep, closure(c, fc.history.times[start].to_pydatetime() + steps * c.step)
            )
            run.episode(ep, labels)
            eps.append(ep)
        if len(eps) > 1:
            ref = names.index("tariff") if "tariff" in names else 0
            pairs = [(ref, k) for k in range(len(eps)) if k != ref]
            if "milp" in names and "reserve" in names and ref != names.index("milp"):
                pairs.append((names.index("milp"), names.index("reserve")))
            for left, right in pairs:
                result = compare(c, eps[left], eps[right])
                result.update(
                    seed=c.seed,
                    day=offset + 1,
                    case=case,
                    experiment=experiment,
                    reference_model=models[left] if models else fc.selected,
                    candidate_model=models[right] if models else fc.selected,
                    factor=factors[right] if factors else None,
                )
                comparisons.append(result)
        return True

    completed = []
    for offset in (0, 9, 19):
        completed.append(group(POLICIES, offset, day, "nominal", "closed_loop_24h"))
    completed.append(group(("milp", "milp"), 9, day, "nominal", "ablation", (fc.seasonal, "ridge")))
    for factor in (0, 0.5, 1, 1.5, 2):
        completed.append(
            group(
                ("tariff", "milp", "reserve"),
                9,
                day // 6,
                "nominal",
                "retrospective_sensitivity",
                factors=(factor,) * 3,
            )
        )
    for case in (
        "flat",
        "underestimate",
        "spike",
        "pump_trip",
        "base_spike",
        "leak",
        "stale_sensor",
        "local_sensor_failure",
        "solver_limit",
    ):
        completed.append(group(("tariff", "milp", "reserve"), 9, day // 6, case, "stress_4h"))
    run.comparisons.extend(comparisons)
    sensitivity = [
        r
        for r in comparisons
        if r["experiment"] == "retrospective_sensitivity"
        and r["reference"] == "tariff"
        and r["candidate"] == "milp"
    ]
    adverse = [
        r["factor"]
        for r in sensitivity
        if r["status"] == "comparable" and r["energy_saving_usd"] <= 0
    ]
    return {
        "complete": all(completed),
        "completed_groups": sum(completed),
        "planned_groups": len(completed),
        "budget_s": global_seconds,
        "budget_granularity": "group",
        "completed_24h_episodes": sum(
            r["experiment"] == "closed_loop_24h" and r["blocked_steps"] == 0 for r in run.summaries
        ),
        "attempted_24h_episodes": sum(r["experiment"] == "closed_loop_24h" for r in run.summaries),
        "first_observed_nonbeneficial_factor": min(adverse) if adverse else None,
        "comparable_sensitivity_points": sum(r["status"] == "comparable" for r in sensitivity),
    }


def demo(run: Run, c: WaterScenario, fc: Forecaster) -> dict:
    known = deterministic(run, c)
    bad = replace(c, capacity_kw=0)
    f = fixture(bad)
    impossible = solve(bad, ObservedState.initial(bad), f)
    run.add_plan(
        plan_record(impossible, f, run.id + "/infeasible", ObservedState.initial(bad)),
        {"experiment": "infeasible_fixture"},
    )
    for case in ("nominal", "stale_sensor"):
        ep = operate(
            c,
            fc,
            108 * fc.history.day,
            fc.history.day // 6,
            "milp",
            case=case,
            run_id=run.id + "/" + case,
        )
        run.episode(ep, {"case": case, "experiment": "interactive_4h"})
    return {"known": known, "infeasible_check": impossible.status, "closed_loop_requested_hours": 4}
