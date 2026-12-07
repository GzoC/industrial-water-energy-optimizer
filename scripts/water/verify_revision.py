"""Reconcile R03 exports against dispatch and compare the same episodes in R02."""

import argparse
import csv
import json
from math import isclose
from pathlib import Path

from energy_forecast.water.reporting import experiment_label


def table(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def runs(root):
    return {read(p)["seed"]: p.parent for p in root.glob("*/manifest.json")}


def episode_key(row):
    return tuple(
        row.get(k) for k in ("experiment", "day", "case", "factor", "experimental_model", "policy")
    )


def reconcile(folder, seed):
    metrics = read(folder / "metrics.json")
    pairs = metrics["comparisons"]
    csv_pairs = table(folder / "comparisons.csv")
    markdown = (folder / "RESULTS.md").read_text(encoding="utf-8").splitlines()
    dispatch = table(folder / "dispatch.csv")
    hours = read(folder / "scenario.json")["step_minutes"] / 60
    receipts = []
    for pair, csv_pair in zip(pairs, csv_pairs, strict=True):
        for name in ("reference_executed", "candidate_executed", "status"):
            assert pair[name] == csv_pair[name]
        assert json.loads(csv_pair["raw_costs_usd"]) == pair["raw_costs_usd"]
        assert json.loads(csv_pair["reasons"]) == pair["reasons"]
        delta = pair["energy_saving_usd"]
        assert (
            float(csv_pair["energy_saving_usd"]) if csv_pair["energy_saving_usd"] else None
        ) == delta
        left, right = pair["raw_costs_usd"]
        values = (
            experiment_label(pair, seed),
            pair["reference_requested"] + " → " + pair["reference_executed"],
            str(pair["reference_fallback_steps"]),
            pair["candidate_requested"] + " → " + pair["candidate_executed"],
            str(pair["candidate_fallback_steps"]),
            f"{left:.8f}",
            f"{right:.8f}",
            pair["status"],
            "—" if delta is None else f"{delta:.8f}",
            ", ".join(pair["reasons"]) or "—",
        )
        assert "| " + " | ".join(values) + " |" in markdown
        if (pair["experiment"], pair["reference"], pair["candidate"]) != (
            "closed_loop_24h",
            "tariff",
            "milp",
        ):
            continue
        phases = {}
        for policy, expected in zip(("tariff", "milp"), (left, right), strict=True):
            rows = [
                r
                for r in dispatch
                if r["experiment"] == pair["experiment"]
                and r["day"] == str(pair["day"])
                and r["policy"] == policy
            ]
            assert rows
            phases[policy] = {
                phase: sum(
                    float(r["site_kw"]) * hours * float(r["price_usd_kwh"])
                    for r in rows
                    if r["phase"] == phase
                )
                for phase in ("episode", "closure")
            }
            assert isclose(sum(phases[policy].values()), expected, abs_tol=1e-7)
        if pair["status"] == "comparable":
            assert not pair["reasons"] and isclose(left - right, delta, abs_tol=1e-8)
        else:
            assert pair["reasons"] and delta is None
        receipts.append(
            dict(
                day=pair["day"],
                executed=pair["candidate_executed"],
                status=pair["status"],
                fallback=pair["candidate_fallback_steps"],
                reasons=pair["reasons"],
                costs=phases,
                difference_usd=delta,
            )
        )
    assert len(receipts) == 3
    return {"comparison_rows_checked": len(pairs), "daily": receipts}


def compare_revisions(old, new):
    a, b = (read(p / "metrics.json")["episodes"] for p in (old, new))
    first = {episode_key(r): r for r in a}
    assert set(first) == {episode_key(r) for r in b}
    changed = []
    fields = (
        "energy_cost_usd",
        "final_m3",
        "served_m3",
        "degraded_steps",
        "blocked_steps",
        "violations",
        "closure",
        "executed_policy",
    )
    for r in b:
        original = first[episode_key(r)]
        delta = {}
        for k in fields:
            x, y = original[k], r[k]
            same = isclose(x, y, abs_tol=1e-7) if isinstance(x, (float, int)) else x == y
            if not same:
                delta[k] = [x, y]
        if delta:
            changed.append(
                dict(
                    experiment=r["experiment"],
                    day=r["day"],
                    case=r["case"],
                    policy=r["policy"],
                    model=r["experimental_model"],
                    factor=r["factor"],
                    changes=delta,
                )
            )
    spike = {}

    def forecasts(folder):
        rows = [
            r
            for r in table(folder / "dispatch.csv")
            if r["experiment"] == "stress_4h" and r["case"] == "spike" and r["phase"] == "episode"
        ]
        return {p: [r for r in rows if r["policy"] == p] for p in {r["policy"] for r in rows}}

    previous, current = forecasts(old), forecasts(new)
    for policy in sorted(previous.keys() | current.keys()):
        before, after = previous.get(policy, []), current.get(policy, [])
        if before and after:
            differences = [
                i
                for i, (x, y) in enumerate(zip(before, after, strict=False))
                if x["forecast_m3h"] != y["forecast_m3h"]
            ]
            spike[policy] = dict(
                before_steps=len(before), after_steps=len(after), changed_forecast_steps=differences
            )
    return {
        "matched_episodes": len(b),
        "changed_episode_outcomes": changed,
        "spike_forecasts": spike,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("old", "new", "output"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    old, new = runs(args.old), runs(args.new)
    assert set(old) == set(new) == {42, 43, 44}
    report = {
        seed: dict(**reconcile(new[seed], seed), **compare_revisions(old[seed], new[seed]))
        for seed in sorted(new)
    }
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
