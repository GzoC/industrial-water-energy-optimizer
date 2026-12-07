"""Publish immutable run directories and content hashes."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
import pandas as pd

from .comparison import EpisodeResult
from .contracts import WaterScenario


def json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(type(value).__name__)


def dump(path: Path, value) -> None:
    tmp = path.with_name("." + path.name + "." + uuid4().hex + ".tmp")
    tmp.write_text(
        json.dumps(
            value, default=json_default, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tabulate(rows: list[dict], path: Path, columns=()) -> None:
    df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=columns)
    for key in df:
        if any(isinstance(v, (list, tuple, dict)) for v in df[key]):
            df[key] = df[key].map(
                lambda v: (
                    json.dumps(v, default=json_default, ensure_ascii=False)
                    if isinstance(v, (list, tuple, dict))
                    else v
                )
            )
    df.to_csv(path, index=False, lineterminator="\n")


def experiment_label(row, seed):
    parts = [row.get("experiment", "—"), row.get("case", "—"), f"semilla {row.get('seed', seed)}"]
    for key, label in (("day", "día"), ("factor", "factor"), ("experimental_model", "modelo")):
        if row.get(key) is not None:
            parts.append(f"{label} {row[key]}")
    if "candidate_model" in row:
        parts.append(f"{row['reference_model']} → {row['candidate_model']}")
    return " / ".join(parts)


class Run:
    def __init__(self, root: Path, c: WaterScenario, kind: str):
        root.mkdir(parents=True, exist_ok=True)
        self.id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:10]
        self.path = root / self.id
        self.stage = root / ("." + self.id + ".partial")
        self.stage.mkdir()
        self.start = perf_counter()
        self.c = c
        self.kind = kind
        self.summaries = []
        self.comparisons = []
        self.timings = []
        self.statuses = []
        self.raw_solver_timings = []
        self.horizon_decisions = []
        self.events = []
        self.dispatch = []
        self.plan_count = 0
        self.complete_tasks = []
        dump(self.stage / "scenario.json", c.to_dict())
        (self.stage / "plans.json").write_text("[", encoding="utf-8")
        self.checkpoint()

    def checkpoint(self):
        dump(
            self.stage / "progress.json",
            {
                "run_id": self.id,
                "kind": self.kind,
                "tasks_completed": self.complete_tasks,
                "elapsed_s": perf_counter() - self.start,
                "decisions": len(self.dispatch),
                "plans": self.plan_count,
            },
        )

    def add_plan(self, plan: dict, labels: dict):
        if plan.keys() & labels.keys():
            raise ValueError("Una etiqueta experimental sobrescribiría campos técnicos del plan")
        plan = dict(plan, **labels)
        with (self.stage / "plans.json").open("a", encoding="utf-8") as out:
            if self.plan_count:
                out.write(",")
            json.dump(
                plan,
                out,
                default=json_default,
                allow_nan=False,
                ensure_ascii=False,
                separators=(",", ":"),
            )
        self.plan_count += 1
        self.statuses.append(plan["status"])
        self.timings.append(plan["elapsed_s"])
        if len(plan["target_time"]) == 96 and plan["model"] != "common-announced-closure":
            self.horizon_decisions.append((plan["elapsed_s"], plan["status"]))
        if plan.get("raw_status") is not None:
            self.raw_solver_timings.append(plan["elapsed_s"])

    def episode(self, ep: EpisodeResult, labels: dict):
        # Experiment descriptors are separate from measured fields, including future schema additions.
        allowed = {
            "case",
            "experiment",
            "seed",
            "day",
            "factor",
            "experimental_model",
            "fixture_final_m3",
            "fixture_cost_usd",
        }
        if labels.keys() - allowed:
            raise ValueError(
                f"Etiquetas experimentales desconocidas: {sorted(labels.keys() - allowed)}"
            )
        info = dict(labels, policy=ep.policy)
        self.summaries.append(dict(ep.summary(self.c), **labels))
        self.dispatch.extend(dict(row, **info) for row in ep.dispatch)
        self.events.extend(dict(row, **info) for row in ep.events)
        for plan in ep.plans:
            self.add_plan(plan, info)
        self.complete_tasks.append(info)
        # One atomic recovery record per completed episode while the run is still open.
        checkpoint_dir = self.stage / "recovery"
        checkpoint_dir.mkdir(exist_ok=True)
        dump(
            checkpoint_dir / f"{len(self.complete_tasks):03}.json",
            {
                "labels": info,
                "summary": self.summaries[-1],
                "dispatch": ep.dispatch,
                "events": ep.events,
                "final_state": ep.state,
            },
        )
        self.checkpoint()

    def finish(
        self, metrics: dict, forecast_metrics: dict, *, source_hash=None, planned_rows=None
    ) -> Path:
        for row in self.summaries:
            matches = [
                pair
                for pair in self.comparisons
                if all(
                    pair.get(key) == row.get(key)
                    for key in ("experiment", "seed", "day", "case", "factor")
                )
                and any(
                    pair.get(side) == row["policy"]
                    and pair.get(side + "_model", row.get("experimental_model"))
                    == row.get("experimental_model")
                    for side in ("reference", "candidate")
                )
            ]
            row["comparable_pairs"] = sum(pair["status"] == "comparable" for pair in matches)
            row["comparison_pairs"] = len(matches)
        with (self.stage / "plans.json").open("a", encoding="utf-8") as out:
            out.write("]\n")
        dump(self.stage / "forecast_metrics.json", forecast_metrics)
        tabulate(
            self.dispatch if planned_rows is None else planned_rows,
            self.stage / "dispatch.csv",
            ("time", "phase", "effective", "final_m3"),
        )
        tabulate(
            self.summaries,
            self.stage / "episodes.csv",
            ("policy", "duration_steps", "energy_cost_usd"),
        )
        with (self.stage / "events.jsonl").open("w", encoding="utf-8") as out:
            for row in self.events:
                out.write(
                    json.dumps(row, default=json_default, ensure_ascii=False, allow_nan=False)
                    + "\n"
                )
        tabulate(
            self.comparisons,
            self.stage / "comparisons.csv",
            ("reference", "candidate", "status", "energy_saving_usd"),
        )
        statuses = self.statuses
        perf = {
            "count": len(statuses),
            "median_s": float(np.median(self.timings)) if statuses else None,
            "p95_s": float(np.percentile(self.timings, 95)) if statuses else None,
            "raw_solver_calls": len(self.raw_solver_timings),
            "raw_solver_p95_s": float(np.percentile(self.raw_solver_timings, 95))
            if self.raw_solver_timings
            else None,
            "valid_incumbent_fraction": sum(x in ("optimal", "feasible_limit") for x in statuses)
            / len(statuses)
            if statuses
            else None,
            "optimal_fraction": statuses.count("optimal") / len(statuses) if statuses else None,
            "status_counts": {k: statuses.count(k) for k in sorted(set(statuses))},
        }
        if self.horizon_decisions:
            times, states = zip(*self.horizon_decisions, strict=True)
            perf["horizon_96"] = {
                "count": len(times),
                "median_s": float(np.median(times)),
                "p95_s": float(np.percentile(times, 95)),
                "valid_incumbent_fraction": sum(s in ("optimal", "feasible_limit") for s in states)
                / len(states),
                "optimal_fraction": states.count("optimal") / len(states),
            }
        metrics.update(
            run_id=self.id,
            kind=self.kind,
            comparisons=self.comparisons,
            performance=perf,
            episodes=self.summaries,
            executed_intervals=len(self.dispatch),
            elapsed_s=perf_counter() - self.start,
        )
        dump(self.stage / "metrics.json", metrics)
        lines = [
            "# Resultados de simulación",
            "",
            f"Ejecución `{self.id}` · {self.kind}. Datos y tarifas sintéticos.",
            "",
            f"Intervalos ejecutados (incluido cierre): {len(self.dispatch)}. Planes registrados: {self.plan_count}.",
            "",
            "| Experimento / caso / semilla / día / factor / modelo | Solicitada | Ejecutada | Pasos de respaldo | Agua servida (m³) | Inventario final (m³) | Electricidad (USD) | Pasos bloqueados |",
            "|---|---|---|---:|---:|---:|---:|---:|",
        ]
        for row in self.summaries:
            lines.append(
                f"| {experiment_label(row, self.c.seed)} | {row['requested_policy']} | {row['executed_policy']} | "
                f"{row['degraded_steps']} | {row['served_m3']:.2f} | {row['final_m3']:.2f} | "
                f"{row['energy_cost_usd']:.8f} | {row['blocked_steps']} |"
            )
        if self.kind == "plan":
            lines.extend(
                [
                    "",
                    f"Estado del plan: {metrics['status']}. {metrics['reason']}",
                    f"Objetivo previsto (USD): {metrics.get('objective_usd')}. El CSV describe decisiones previstas.",
                ]
            )
        if self.comparisons:
            lines.extend(
                [
                    "",
                    "## Comparabilidad",
                    "",
                    "| Experimento / caso / semilla / día / factor / modelo | Referencia solicitada → ejecutada | Respaldo ref. | Candidata solicitada → ejecutada | Respaldo cand. | Costo ref. (USD) | Costo cand. (USD) | Resultado | Diferencia eléctrica (USD) | Motivo |",
                    "|---|---|---:|---|---:|---:|---:|---|---:|---|",
                ]
            )
        for row in self.comparisons:
            saving = row["energy_saving_usd"]
            delta = "—" if saving is None else f"{saving:.8f}"
            left, right = row["raw_costs_usd"]
            lines.append(
                f"| {experiment_label(row, self.c.seed)} | {row['reference_requested']} → {row['reference_executed']} | "
                f"{row['reference_fallback_steps']} | {row['candidate_requested']} → {row['candidate_executed']} | "
                f"{row['candidate_fallback_steps']} | {left:.8f} | {right:.8f} | {row['status']} | {delta} | "
                f"{', '.join(row['reasons']) or '—'} |"
            )
        if "sensitivity_summary" in metrics:
            lines.extend(
                ["", "## Incertidumbre", "", metrics["sensitivity_summary"]["description"]]
            )
        lines.extend(
            [
                "",
                "Las cifras incluyen los intervalos de cierre ejecutados. La penalización por maniobra se informa por separado en episodes.csv. Una comparación sin equivalencia conserva únicamente costos brutos.",
            ]
        )
        (self.stage / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if self.dispatch:
            self.plot()
        # Resolve the source checkout rather than the caller's current directory.
        base = Path(__file__).resolve().parents[3]
        commit = None
        dirty = None
        if (base / ".git").exists():
            commit = (
                subprocess.run(
                    ["git", "-C", str(base), "rev-parse", "HEAD"], capture_output=True, text=True
                ).stdout.strip()
                or None
            )
            dirty = bool(
                subprocess.run(
                    ["git", "-C", str(base), "status", "--porcelain", "--untracked-files=no"],
                    capture_output=True,
                    text=True,
                ).stdout.strip()
            )
        recovery = self.stage / "recovery"
        if recovery.is_dir():
            for record in recovery.glob("*.json"):
                record.unlink()
            recovery.rmdir()
        hashes = {p.name: digest(p) for p in sorted(self.stage.iterdir()) if p.is_file()}
        dump(
            self.stage / "manifest.json",
            {
                "run_id": self.id,
                "seed": self.c.seed,
                "source_sha256": source_hash,
                "commit": commit,
                "tracked_changes": dirty,
                "module_sha256": {
                    p.name: digest(p) for p in sorted(Path(__file__).parent.glob("*.py"))
                },
                "dependencies": {
                    k: version(k) for k in ("numpy", "pandas", "scipy", "scikit-learn", "streamlit")
                },
                "python": sys.version,
                "platform": platform.platform(),
                "processor": platform.processor() or platform.machine(),
                "logical_cpus": os.cpu_count(),
                "solver_seconds": self.c.solver_seconds,
                "requested_gap": self.c.relative_gap,
                "files_sha256": hashes,
            },
        )
        self.stage.rename(self.path)
        return self.path

    def plot(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        first = self.complete_tasks[0]
        keys = ("policy", "day", "case", "seed", "experiment", "experimental_model", "factor")
        rows = [r for r in self.dispatch if all(r.get(k) == first.get(k) for k in keys)]
        if not rows:
            return
        fig = Figure(figsize=(8, 3.4), layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.plot(
            range(len(rows) + 1),
            [rows[0]["initial_m3"], *[r["final_m3"] for r in rows]],
            color="#156976",
            label=first["policy"],
        )
        for limit in (self.c.min_m3, self.c.max_m3):
            ax.axhline(limit, color="#ad581e", linestyle="--")
        ax.set(
            xlabel="Intervalos transcurridos",
            ylabel="Inventario (m³)",
            title="Volumen realizado durante la simulación",
        )
        ax.legend()
        fig.savefig(self.stage / "inventory.png", dpi=140)
