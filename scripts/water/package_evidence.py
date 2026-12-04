"""Verify finished R02 runs, archive them and summarize measured hybrid performance."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Resultados R02",
        "",
        "| Semilla | Planes MILP válidos / intentos | Respaldo en los tres días (pasos) | Días comparables frente a tarifa | Diferencia eléctrica a favor de la política ejecutada (USD) |",
        "|---:|---:|---:|---:|---|",
    ]
    archives = []
    for root in args.roots:
        for manifest in sorted(root.glob("*/manifest.json")):
            folder = manifest.parent
            m = read(manifest)
            result = read(folder / "metrics.json")
            for name, expected in m["files_sha256"].items():
                if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
                    raise ValueError(f"Huella incorrecta: {folder / name}")
            if result["kind"] == "benchmark":
                if not result["complete"]:
                    raise ValueError(f"Evaluación parcial: {folder}")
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
                    ", ".join(f"día {r['day']} ({r['energy_saving_usd']:+.4f})" for r in valid)
                    or "Sin cifra comparable"
                )
                lines.append(
                    f"| {m['seed']} | {sum(r['valid_service_plans'] for r in rows)}/{sum(r['service_plans'] for r in rows)} | {sum(r['degraded_steps'] for r in rows)} | {len(valid)}/{len(pairs)} | {money} |"
                )
            zpath = args.output / f"{result['kind']}-{m['seed']}-{folder.name}.zip"
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(folder.iterdir()):
                    if file.is_file():
                        archive.write(file, folder.name + "/" + file.name)
            with zipfile.ZipFile(zpath) as archive:
                if archive.testzip() is not None:
                    raise ValueError(f"CRC incorrecto: {zpath}")
            archives.append(
                f"- [{zpath.name}]({zpath.name}) · manifiesto interno en `{folder.name}/manifest.json`."
            )
    lines.extend(
        [
            "",
            "Los importes comparables incluyen servicio y cierre. Cada episodio con respaldo mide la combinación del asesor y el control local por nivel. Las tablas por semilla, día y política están en episodes.csv. phase_totals separa el costo eléctrico, el objetivo con maniobras, la energía, el agua servida y los precios de cada fase.",
            "",
            *archives,
        ]
    )
    (args.output / "OUTCOMES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
