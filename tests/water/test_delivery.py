import csv
import json
import subprocess
from pathlib import Path

import pytest

from energy_forecast.water.contracts import WaterScenario, fixture
from energy_forecast.water.reporting import digest


def test_json_series_and_history():
    root = Path(__file__).resolve().parents[2]
    c = WaterScenario.from_dict(
        json.loads((root / "docs/water/fixtures/p1-unavailable.json").read_text())
    )
    assert c == WaterScenario.from_dict(c.to_dict())
    assert not fixture(c).intervals[0].available[0]
    bad = c.to_dict()
    bad["announced_intervals"][1]["time"] = c.start
    with pytest.raises(ValueError, match="desalineados"):
        WaterScenario.from_dict(bad)


def test_w19_w20_cli_outside_checkout_and_immutable_exports(tmp_path):
    import sys

    exe = [sys.executable, "-m", "energy_forecast.cli", "water"]
    root = Path(__file__).resolve().parents[2]
    scenario = root / "docs/water/fixtures/p1-unavailable.json"
    cmd = [*exe, "plan", "--scenario", str(scenario), "--output", "reports"]
    for _ in range(2):
        subprocess.run(cmd, cwd=tmp_path, check=True, capture_output=True)
    runs = list((tmp_path / "reports").iterdir())
    assert len(runs) == 2
    for run in runs:
        manifest = json.loads((run / "manifest.json").read_text())
        assert all(
            digest(run / name) == expected for name, expected in manifest["files_sha256"].items()
        )
        plan = json.loads((run / "plans.json").read_text(encoding="utf-8"))[0]
        with (run / "dispatch.csv").open() as source:
            rows = list(csv.DictReader(source))
        assert len(rows) == 2 and all(
            r["phase"] == "planned" and int(r["p1_on"]) == 0 for r in rows
        )
        assert [float(r["projected_m3"]) for r in rows] == plan["audit"]["volumes_m3"][1:]
    bad = root / "docs/water/fixtures/infeasible-capacity.json"
    assert (
        subprocess.run(
            [*exe, "plan", "--scenario", str(bad), "--output", "adverse"], cwd=tmp_path
        ).returncode
        == 2
    )
    custom = tmp_path / "bad.json"
    custom.write_text('{"capacity_kw":false}')
    assert subprocess.run([*exe, "plan", "--scenario", str(custom)], cwd=tmp_path).returncode == 4
