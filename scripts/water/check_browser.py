import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

folder = Path(os.environ.get("WATER_BROWSER_EVIDENCE", "docs/water/evidence/r03/browser"))
folder.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(
        os.environ.get("WATER_BROWSER_URL", "http://127.0.0.1:8522"), wait_until="domcontentloaded"
    )
    page.get_by_text("Agua y energía · Simulación", exact=True).first.click(timeout=60000)
    button = page.get_by_role("button", name="Ejecutar simulación")
    button.click()
    page.get_by_role("tab", name="Operación").wait_for(timeout=240000)

    if page.locator('[data-testid="stException"]').count():
        raise RuntimeError(page.locator('[data-testid="stException"]').inner_text())
    page.get_by_text("Estanque al inicio", exact=True).wait_for()
    page.get_by_role("tab", name="Operación").scroll_into_view_if_needed()
    page.screenshot(path=folder / "nominal-desktop.png")
    page.get_by_role("tab", name="Datos y evidencia").click()
    with page.expect_download() as dl:
        page.get_by_role("button", name="Descargar dispatch.csv").click()
    dest = folder / "dispatch-preview.csv"
    dl.value.save_as(dest)
    assert dest.read_text(encoding="utf-8").splitlines()[0].count(",") > 20
    page.get_by_role("tab", name="Plan", exact=True).click()
    page.screenshot(path=folder / "plan-desktop.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("tab", name="Operación").click()
    page.get_by_text("Estanque al inicio", exact=True).scroll_into_view_if_needed()
    page.screenshot(path=folder / "nominal-mobile.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1440, "height": 1000})

    def choose(label, option):
        page.get_by_role("combobox", name=label, exact=True).click()
        page.get_by_role("combobox", name=label, exact=True).fill(option)
        page.get_by_role("combobox", name=label, exact=True).press("Enter")
        page.get_by_text(
            "Ejecuta el escenario para ver el plan y la operación simulada."
        ).wait_for()
        assert not page.get_by_role("tab", name="Operación").count()
        button.click()
        page.get_by_role("tab", name="Operación").wait_for(timeout=240000)

    choose("Perturbación", "Sensor obsoleto")
    page.get_by_text(
        "Asesor bloqueado · control local por nivel.", exact=False
    ).scroll_into_view_if_needed()
    page.screenshot(path=folder / "degraded-desktop.png")
    choose("Escenario", "Capacidad inviable")
    page.get_by_text("Recomendación bloqueada.", exact=False).scroll_into_view_if_needed()
    page.screenshot(path=folder / "infeasible-desktop.png")
    page.get_by_text("Despacho sintético", exact=True).first.click()
    page.get_by_text("Pronóstico diario (UCI)", exact=True).first.click()
    assert not page.locator('[data-testid="stException"]').count()
    (folder / "checks.json").write_text(
        json.dumps(
            {
                "browser": browser.version,
                "desktop": [1440, 1000],
                "mobile": [390, 844],
                "download_bytes": dest.stat().st_size,
                "page_errors": errors,
                "invalidated_old_result": True,
            },
            indent=2,
        )
    )
    browser.close()
