"""CLI for water experiments. Expensive imports are deferred to execution."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfoNotFoundError

from .contracts import WaterScenario


def register(commands: argparse._SubParsersAction):
    water = commands.add_parser("water", help="Simulación de estanque y bombeo")
    sub = water.add_subparsers(dest="water_command", required=True)
    for name, default in (
        ("generate", "data/water-demo"),
        ("plan", "reports/water-plan"),
        ("demo", "reports/water-demo"),
        ("benchmark", "reports/water-benchmark"),
    ):
        p = sub.add_parser(name)
        p.add_argument("--output", type=Path, default=Path(default))
        if name != "benchmark":
            p.add_argument("--scenario", type=Path)
        if name in ("generate", "demo"):
            p.add_argument("--seed", type=int)
        if name != "generate":
            p.add_argument("--solver-seconds", type=float)
        if name == "benchmark":
            p.add_argument("--data", type=Path, default=Path("data/water-demo"))
            p.add_argument(
                "--only-seed",
                type=int,
                choices=(42, 43, 44),
                help="Reproducir una semilla del protocolo congelado",
            )
            p.add_argument("--mode", choices=("quick", "extended"), default="quick")
            p.add_argument(
                "--budget-seconds",
                type=float,
                default=14400,
                help="Presupuesto por semilla, comprobado entre grupos",
            )


def generate_files(root: Path, c: WaterScenario):
    from .forecasting import GENERATOR, generate
    from .reporting import digest, dump

    if root.exists():
        raise ValueError(f"Destino existente: {root}. Elige un directorio nuevo.")
    root.parent.mkdir(parents=True, exist_ok=True)
    stage = root.with_name("." + root.name + "." + uuid4().hex + ".partial")
    stage.mkdir()
    generate(c).to_csv(stage / "observations.csv", index=False, lineterminator="\n")
    dump(stage / "scenario.json", c.to_dict())
    dump(
        stage / "manifest.json",
        {
            "generator": dict(GENERATOR, **asdict(c.generator)),
            "seed": c.seed,
            "sha256": {p: digest(stage / p) for p in ("observations.csv", "scenario.json")},
        },
    )
    stage.rename(root)
    return root


def execute(args) -> int:
    try:
        import pandas as pd

        from .contracts import ObservedState, fixture, number
        from .evaluation import benchmark, demo
        from .forecasting import generate, train
        from .optimization import plan_record, solve
        from .reporting import Run, digest

        kind = args.water_command
        scenario = args.data / "scenario.json" if kind == "benchmark" else args.scenario
        c = (
            WaterScenario.from_dict(json.loads(scenario.read_text(encoding="utf-8")))
            if scenario
            else WaterScenario()
        )
        if getattr(args, "seed", None) is not None:
            c = replace(c, seed=args.seed)
        if getattr(args, "solver_seconds", None) is not None:
            c = replace(c, solver_seconds=args.solver_seconds)
        if kind == "generate":
            print(generate_files(args.output, c))
            return 0
        if kind == "benchmark":
            number(args.budget_seconds, "budget-seconds", positive=True)
            inputs = json.loads((args.data / "manifest.json").read_text(encoding="utf-8"))
            for name in ("scenario.json", "observations.csv"):
                if digest(args.data / name) != inputs["sha256"][name]:
                    raise ValueError(f"Huella inválida: {name}. Regenera el conjunto.")
            if c.seed != 42:
                raise ValueError("El benchmark congelado usa el conjunto base con seed 42")
            seeds = (42, 43, 44) if args.mode == "extended" else (42,)
            if args.only_seed is not None:
                seeds = (args.only_seed,)
            for seed in seeds:
                config = replace(c, seed=seed)
                run = Run(args.output, config, kind)
                data = (
                    pd.read_csv(
                        args.data / "observations.csv",
                        parse_dates=["time"],
                        float_precision="round_trip",
                    )
                    if seed == 42
                    else generate(config)
                )
                model = train(config, data)
                metrics = benchmark(run, config, model, global_seconds=args.budget_seconds)
                source_hash = (
                    digest(args.data / "observations.csv")
                    if seed == 42
                    else hashlib.sha256(
                        data.to_csv(index=False, lineterminator="\n").encode()
                    ).hexdigest()
                )
                print(run.finish(metrics, model.metrics, source_hash=source_hash), flush=True)
                if not metrics["complete"]:
                    return 3
            return 0
        run = Run(args.output, c, kind)
        if kind == "demo":
            data = generate(c)
            model = train(c, data)
            results = demo(run, c, model)
            source_hash = hashlib.sha256(
                data.to_csv(index=False, lineterminator="\n").encode()
            ).hexdigest()
            print(run.finish(results, model.metrics, source_hash=source_hash))
            status = results["known"]["status"]
            if results["infeasible_check"] != "infeasible":
                return 4
        else:
            f = fixture(c)
            plan = solve(c, ObservedState.initial(c), f)
            run.add_plan(
                plan_record(plan, f, run.id + "/known", ObservedState.initial(c)),
                {"experiment": "known_fixture"},
            )
            rows = [
                {
                    "time": row.time.isoformat(),
                    "phase": "planned",
                    "p1_on": a[0],
                    "p2_on": a[1],
                    "demand_m3h": row.demand_m3h,
                    "site_kw": plan.audit.site_kw[k],
                    "price_usd_kwh": row.price_usd_kwh,
                    "projected_m3": plan.audit.volumes_m3[k + 1],
                }
                for k, (row, a) in enumerate(zip(f.intervals, plan.actions, strict=False))
            ]
            print(
                run.finish(
                    {
                        "status": plan.status,
                        "reason": plan.reason,
                        "objective_usd": plan.audit.objective_usd if plan.valid else None,
                    },
                    {},
                    planned_rows=rows,
                )
            )
            status = plan.status
        return {"optimal": 0, "feasible_limit": 0, "infeasible": 2, "unknown": 3, "error": 4}[
            status
        ]
    except (ImportError, ValueError, TypeError, OSError, KeyError, ZoneInfoNotFoundError) as exc:
        print(
            f"Error de agua: {exc}. Comprueba entradas y ejecuta uv sync --locked --extra water.",
            file=sys.stderr,
        )
        return 4
