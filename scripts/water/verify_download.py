import csv
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as api:
    br = api.chromium.launch(channel="msedge")
    page = br.new_page(accept_downloads=True)
    page.goto(os.environ.get("WATER_BROWSER_URL", "http://127.0.0.1:8522"))
    page.get_by_text("Agua y energía · Simulación", exact=True).first.click()
    page.get_by_text("Calcular sensibilidad al error de demanda", exact=True).click()
    page.get_by_role("button", name="Ejecutar simulación").click()
    page.get_by_role("tab", name="Incertidumbre").click(timeout=240000)
    page.get_by_text(
        "Sensibilidad retrospectiva · regla tarifaria frente a MILP", exact=True
    ).wait_for()
    page.get_by_role("tab", name="Operación").click()
    displayed = page.get_by_role("tabpanel", name="Operación").inner_text()
    page.get_by_role("tab", name="Datos y evidencia").click()

    def download(name):
        with page.expect_download() as pending:
            page.get_by_role("button", name=name, exact=True).click()
        return Path(pending.value.path()).read_bytes()

    blob = download("Descargar evidencia completa (ZIP)")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.testzip() is None
        m = json.loads(z.read("manifest.json"))
        assert all(hashlib.sha256(z.read(k)).hexdigest() == v for k, v in m["files_sha256"].items())
        csv_blob = download("Descargar dispatch.csv")
        assert csv_blob == z.read("dispatch.csv")
        rows = list(csv.DictReader(io.StringIO(csv_blob.decode())))
        metrics = json.loads(z.read("metrics.json"))
        assert [r["factor"] for r in metrics["retrospective_sensitivity"]] == [0, 0.5, 1, 1.5, 2]
        assert len(rows) == metrics["executed_intervals"]
        assert metrics["sensitivity_summary"]["tested"] == 5
        assert metrics["run_id"] in z.read("RESULTS.md").decode()
        first = next(
            r
            for r in rows
            if r["policy"] == "milp"
            and r["experiment"] == "interactive_4h"
            and r["phase"] == "episode"
        )
        assert f"{float(first['initial_m3']):.1f} m³" in displayed
        assert f"{float(first['actual_demand_m3h']):.1f} m³/h" in displayed
        assert f"{float(first['price_usd_kwh']):.2f} USD/kWh" in displayed
        assert f"Estanque {float(first['final_m3']):.1f} /" in displayed
        for pump, on in enumerate(json.loads(first["effective"]), start=1):
            assert f"P{pump} {'encendida' if on else 'detenida'}" in displayed
        p = (
            Path(os.environ.get("WATER_BROWSER_EVIDENCE", "docs/water/evidence/r03/browser"))
            / "checks.json"
        )
        result = json.loads(p.read_bytes())
        result.update(
            sensitivity_factors=[0, 0.5, 1, 1.5, 2],
            displayed_volume_matches_csv=True,
            verified_dispatch_time=first["time"],
            verified_fields=[
                "initial_m3",
                "actual_demand_m3h",
                "price_usd_kwh",
                "effective",
                "final_m3",
            ],
            run_id=metrics["run_id"],
            sensitivity_summary=metrics["sensitivity_summary"],
            zip_crc_checked=True,
            zip_sha256_checked=True,
            dispatch_matches_zip=True,
            dispatch_rows_in_sensitivity_run=len(rows),
        )
        p.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    br.close()
