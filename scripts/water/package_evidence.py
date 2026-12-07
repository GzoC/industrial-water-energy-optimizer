"""Verify finished water runs, archive them and summarize measured hybrid performance."""

import argparse
import csv
import hashlib
import json
import zipfile
from collections import Counter
from math import ceil, floor, isclose
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def daily_key(record):
    return record.get("experiment"), record.get("policy"), str(record.get("day"))


def audit_daily_episodes(folder, episodes):
    """Reconstruct daily service decisions and closure totals from exported records."""
    with (folder / "dispatch.csv").open(encoding="utf-8", newline="") as stream:
        dispatch = list(csv.DictReader(stream))
    plans = read(folder / "plans.json")
    scenario = read(folder / "scenario.json")
    hours = scenario["step_minutes"] / 60
    per_step = [p["flow_m3h"] * hours for p in scenario["pumps"]]
    details = []
    for episode in episodes:
        key = daily_key(episode)
        rows = [r for r in dispatch if daily_key(r) == key]
        attempts = [p for p in plans if daily_key(p) == key and p["phase"] == "episode"]
        service = [r for r in rows if r["phase"] == "episode"]
        counts = {
            "executed_steps": len(service),
            "planned_steps": len(service) + episode["blocked_steps"],
            "attempted_steps": len(service) + int(bool(episode["blocked_steps"])),
            "degraded_steps": sum(r["decision_source"] == "local_level" for r in service),
            "advisor_accepted": sum(
                r["mode"] != "degraded" and r["reason"] == "accepted" for r in service
            ),
            "advisor_overrides": sum(
                r["mode"] != "degraded" and r["reason"] != "accepted" for r in service
            ),
            "valid_service_plans": sum(p["validated"] for p in attempts),
            "highs_calls": sum(p["highs_invoked"] for p in attempts),
            "service_plans": len(attempts),
        }
        if any(episode[k] != v for k, v in counts.items()):
            raise ValueError(f"Discrepancia en los conteos del día {episode['day']} de {folder}")
        for phase, totals in episode["phase_totals"].items():
            group = [r for r in rows if r["phase"] == phase]
            cost = sum(float(r["base_cost_usd"]) + float(r["pump_cost_usd"]) for r in group)
            if not isclose(cost, totals["energy_cost_usd"], abs_tol=1e-6):
                raise ValueError(f"Discrepancia de costo de {phase} en {folder}")
        if episode["policy"] == "milp":
            reasons = Counter(p["diagnostic"].get("code") for p in attempts if not p["validated"])
            incompatible = 0
            if per_step[0] == per_step[1]:
                for plan in attempts:
                    if plan["status"] != "infeasible":
                        continue
                    origin = plan["initial_state"]["volume_m3"] - hours * (
                        sum(plan["demand_m3h"]) + sum(plan["loss_m3h"])
                    )
                    center = scenario["target_m3"] - origin
                    width = scenario["terminal_tolerance_m3"] + scenario["volume_tol_m3"]
                    incompatible += max(0, ceil((center - width) / per_step[0])) > floor(
                        (center + width) / per_step[0]
                    )
            details.append(
                f"| {episode['seed']} | {episode['day']} | {len(attempts)} | {counts['valid_service_plans']} | {reasons['terminal_lattice']} | {incompatible if per_step[0] == per_step[1] else '—'} | {counts['degraded_steps']} | {episode['blocked_steps']} | {episode['closure']} |"
            )
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Resultados de la simulación de agua y energía",
        "",
        "| Semilla | Planes MILP válidos / intentos | Respaldo / decisiones ejecutadas (también sobre 288 programadas) | Días comparables frente a tarifa | Diferencia eléctrica tarifa menos candidata ejecutada por día (USD) |",
        "|---:|---:|---:|---:|---|",
    ]
    sensitivity_lines = []
    archives = []
    daily_totals = []
    details = []
    for root in args.roots:
        for manifest in sorted(root.glob("*/manifest.json")):
            folder = manifest.parent
            m = read(manifest)
            result = read(folder / "metrics.json")
            expected_files = set(m["files_sha256"]) | {"manifest.json"}
            if {file.name for file in folder.iterdir() if file.is_file()} != expected_files:
                raise ValueError(f"Archivos fuera del manifiesto o ausentes: {folder}")
            for name, expected in m["files_sha256"].items():
                if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
                    raise ValueError(f"Huella incorrecta: {folder / name}")
            if result["kind"] == "benchmark":
                if not result["complete"]:
                    raise ValueError(f"Evaluación parcial: {folder}")
                daily = [r for r in result["episodes"] if r["experiment"] == "closed_loop_24h"]
                if len(daily) != 15 or result["completed_groups"] != 18:
                    raise ValueError(f"Cobertura experimental incompleta: {folder}")
                details.extend(audit_daily_episodes(folder, daily))
                for episode in daily:
                    summary = {
                        key: episode[key]
                        for key in (
                            "seed",
                            "day",
                            "policy",
                            "executed_policy",
                            "planned_steps",
                            "attempted_steps",
                            "executed_steps",
                            "advisor_accepted",
                            "advisor_overrides",
                            "degraded_steps",
                            "blocked_steps",
                            "highs_calls",
                            "solver_limits",
                            "precheck_rejections",
                            "service_plans",
                            "valid_service_plans",
                            "closure",
                            "comparable_pairs",
                            "comparison_pairs",
                        )
                    }
                    for phase, totals in episode["phase_totals"].items():
                        for key, value in totals.items():
                            summary[f"{phase}_{key}"] = (
                                json.dumps(value) if isinstance(value, list) else value
                            )
                    daily_totals.append(summary)
                rows = [
                    r
                    for r in result["episodes"]
                    if r["experiment"] == "closed_loop_24h" and r["policy"] == "milp"
                ]
                pairs = [
                    r
                    for r in result["comparisons"]
                    if r["experiment"] == "closed_loop_24h"
                    and r["reference"] == "tariff"
                    and r["candidate"] == "milp"
                ]
                valid = [r for r in pairs if r["status"] == "comparable"]
                money = (
                    ", ".join(
                        f"día {r['day']} {r['candidate_executed']} ({r['energy_saving_usd']:+.8f})"
                        for r in valid
                    )
                    or "Sin cifra comparable"
                )
                executed = sum(r["executed_steps"] for r in rows)
                fallback = sum(r["degraded_steps"] for r in rows)
                planned = sum(r["planned_steps"] for r in rows)
                fraction = (
                    f"{fallback}/{executed} ({fallback / executed:.1%})"
                    if executed
                    else "0/0 (sin ejecución)"
                )
                uncertainty = result.get("sensitivity_summary")
                if uncertainty:
                    sensitivity_lines.append(
                        f"- Semilla {m['seed']} · {uncertainty['description']}"
                    )
                    for point in result["comparisons"]:
                        if point["experiment"] == "retrospective_sensitivity" and (
                            point["reference"],
                            point["candidate"],
                        ) == ("tariff", "milp"):
                            delta = point["energy_saving_usd"]
                            value = (
                                f"{delta:+.8f} USD"
                                if delta is not None
                                else ", ".join(point["reasons"])
                            )
                            sensitivity_lines.append(
                                f"  - Factor {point['factor']:g} · {point['candidate_executed']} · {point['status']} · {value}"
                            )
                lines.append(
                    f"| {m['seed']} | {sum(r['valid_service_plans'] for r in rows)}/{sum(r['service_plans'] for r in rows)} | {fraction}, {fallback}/{planned} programadas | {len(valid)}/{len(pairs)} | {money} |"
                )
            zpath = args.output / f"{result['kind']}-{m['seed']}-{folder.name}.zip"
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(folder.iterdir()):
                    if file.is_file():
                        archive.write(file, folder.name + "/" + file.name)
            with zipfile.ZipFile(zpath) as archive:
                if archive.testzip() is not None:
                    raise ValueError(f"CRC incorrecto: {zpath}")
                for name, expected in m["files_sha256"].items():
                    data = archive.read(f"{folder.name}/{name}")
                    if hashlib.sha256(data).hexdigest() != expected:
                        raise ValueError(f"Huella incorrecta dentro de {zpath}: {name}")
            archives.append(
                f"- [{zpath.name}]({zpath.name}) · manifiesto interno en `{folder.name}/manifest.json`."
            )
    lines.extend(
        [
            "",
            "Los importes comparables incluyen servicio y cierre. Cada episodio con respaldo mide la combinación del asesor y el control local por nivel. Las tablas por semilla, día y política están en episodes.csv. phase_totals separa el costo eléctrico, el objetivo con maniobras, la energía, el agua servida y los precios de cada fase.",
            "",
            "## Sensibilidad retrospectiva",
            "",
            *sensitivity_lines,
            "",
            "Se conserva cada punto ensayado. Son comparaciones eléctricas sintéticas; por sí solas no justifican una recomendación de planta.",
            "",
            "## Diagnósticos diarios del MILP nominal",
            "",
            "La primera causa registrada puede aparecer antes del último intervalo. Para cada plan inviable también se comprobó si algún incremento entero de bombeo podía llevar el volumen final a 66 ±2 m³. Esta condición necesaria puede fallar junto a otra restricción.",
            "",
            "| Semilla | Día | Intentos de plan | Planes válidos | Primera causa terminal | Inviables incompatibles con 66 ±2 m³ | Pasos de respaldo | Pasos sin decisión | Cierre |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---|",
            *details,
            "",
            "[Decisiones, costos y cierres por semilla, día y política (CSV)](DAILY.csv)."
            if daily_totals
            else "",
            "",
            *archives,
        ]
    )
    if daily_totals:
        with (args.output / "DAILY.csv").open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=daily_totals[0].keys())
            writer.writeheader()
            writer.writerows(sorted(daily_totals, key=lambda r: (r["seed"], r["day"], r["policy"])))
    (args.output / "OUTCOMES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
