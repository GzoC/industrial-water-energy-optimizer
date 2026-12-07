"""Streamlit presentation. Each button run publishes a single coherent evidence bundle."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from .comparison import close_episode, compare, sensitivity_summary
from .contracts import ObservedState, WaterScenario, fixture
from .control import operate
from .evaluation import POLICIES, closure
from .forecasting import MODEL_VERSION, generate, train
from .optimization import plan_record, solve
from .reporting import Run

NAMES = {
    "fixed": "Horario fijo",
    "level": "Control por nivel",
    "tariff": "Nivel y tarifa",
    "milp": "MILP nominal",
    "reserve": "MILP con reserva",
}
CASES = {
    "nominal": "Sin perturbación",
    "flat": "Tarifa plana",
    "underestimate": "Demanda subestimada",
    "spike": "Pico de demanda",
    "pump_trip": "Caída de P1",
    "base_spike": "Aumento de carga base",
    "leak": "Fuga exógena",
    "stale_sensor": "Sensor obsoleto",
    "local_sensor_failure": "Pérdida de ambos sensores",
    "solver_limit": "Presupuesto agotado",
}
TABS = ["Operación", "Comparación", "Plan", "Incertidumbre", "Datos y evidencia"]


def interactive(c: WaterScenario, case: str, policy: str, sensitivity: bool = False) -> dict:
    with tempfile.TemporaryDirectory() as temporary:
        run = Run(Path(temporary), c, "interactive")
        f = fixture(c)
        plan = solve(c, ObservedState.initial(c), f)
        known = plan_record(plan, f, run.id + "/known", ObservedState.initial(c))
        run.add_plan(known, {"experiment": "known_fixture"})
        info = {"known_status": plan.status, "selected_policy": policy, "perturbation": case}
        forecasts = {}
        episodes = {}
        sensitivity_rows = []
        source_hash = None
        if plan.valid:
            data = generate(c)
            source_hash = hashlib.sha256(
                data.to_csv(index=False, lineterminator="\n").encode()
            ).hexdigest()
            fc = train(c, data)
            forecasts = fc.metrics
            start = 108 * fc.history.day
            steps = fc.history.day // 6
            end = fc.history.times[start].to_pydatetime() + steps * c.step
            for name in POLICIES:
                ep = operate(c, fc, start, steps, name, case=case, run_id=run.id)
                close_episode(c, ep, closure(c, end))
                episodes[name] = ep
                labels = {
                    "case": case,
                    "experiment": "interactive_4h",
                    "seed": c.seed,
                    "experimental_model": fc.selected,
                }
                run.episode(ep, labels)
            for name in ("fixed", "level", "milp", "reserve"):
                run.comparisons.append(
                    dict(compare(c, episodes["tariff"], episodes[name]), **labels)
                )
            run.comparisons.append(
                dict(compare(c, episodes["milp"], episodes["reserve"]), **labels)
            )
            if sensitivity:
                for factor in (0, 0.5, 1, 1.5, 2):
                    pair = []
                    for name in ("tariff", "milp"):
                        trial = operate(
                            c,
                            fc,
                            start,
                            steps,
                            name,
                            case=case,
                            error_factor=factor,
                            run_id=f"{run.id}/sensitivity/{factor}",
                        )
                        close_episode(c, trial, closure(c, end))
                        run.episode(
                            trial,
                            {
                                "case": case,
                                "experiment": "retrospective_sensitivity",
                                "factor": factor,
                                "seed": c.seed,
                                "experimental_model": fc.selected,
                            },
                        )
                        pair.append(trial)
                    sensitivity_rows.append(
                        dict(
                            compare(c, *pair),
                            factor=factor,
                            experiment="retrospective_sensitivity",
                            case=case,
                            seed=c.seed,
                            experimental_model=fc.selected,
                        )
                    )
                info["retrospective_sensitivity"] = sensitivity_rows
                info["sensitivity_summary"] = sensitivity_summary(sensitivity_rows)
                run.comparisons.extend(sensitivity_rows)
        selected = episodes.get(policy)
        folder = run.finish(info, forecasts, source_hash=source_hash)
        files = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        return {
            "known": known,
            "selected": selected,
            "summaries": [r for r in run.summaries if r["experiment"] == "interactive_4h"],
            "sensitivity": sensitivity_rows,
            "comparisons": [r for r in run.comparisons if r["experiment"] == "interactive_4h"],
            "files": files,
            "zip": buffer.getvalue(),
            "id": run.id,
            "forecast": forecasts,
        }


def time_label(ts, c):
    return pd.Timestamp(ts).tz_convert(c.timezone).strftime("%d/%m %H:%M %z")


def render_water():
    st.subheader("Agua y energía · Simulación")
    st.caption(
        "Dos bombas abastecen un estanque industrial. Datos y tarifas sintéticos · America/Santiago"
    )
    a, b, d = st.columns(3)
    scenario = a.selectbox("Escenario", ["Nominal", "Capacidad inviable"])
    policy = b.selectbox("Estrategia", list(NAMES), format_func=NAMES.get, index=3)
    case = d.selectbox("Perturbación", list(CASES), format_func=CASES.get)
    a, b = st.columns(2)
    hours = a.selectbox("Horizonte del plan (h)", [4, 12, 24], index=2)
    seed = b.number_input("Semilla", value=42, min_value=0, max_value=2**31 - 1)
    sensitivity = st.checkbox("Calcular sensibilidad al error de demanda")
    c = WaterScenario(horizon_steps=hours * 4, seed=seed)
    if scenario == "Capacidad inviable":
        c = replace(c, capacity_kw=12)
    key = (c, case, policy, sensitivity, MODEL_VERSION)
    if st.session_state.get("water_key") != key:
        st.session_state.pop("water_result", None)
    if st.button("Ejecutar simulación", type="primary"):
        st.session_state.pop("water_result", None)
        st.session_state["water_key"] = key
        try:
            with st.spinner("Calculando el plan y simulando cuatro horas de operación…"):
                st.session_state["water_result"] = interactive(c, case, policy, sensitivity)
        except (ValueError, RuntimeError, OSError) as exc:
            st.error(f"La simulación se interrumpió. {exc}")
    result = st.session_state.get("water_result")
    if result is None:
        st.info("Ejecuta el escenario para ver el plan y la operación simulada.")
        return
    op, comparison, plan_tab, uncertainty, evidence = st.tabs(TABS)
    known = result["known"]
    ep = result["selected"]
    with op:
        if ep is None:
            st.error(
                f"Plan del escenario: {known['status']}. {known['reason']}. Recomendación bloqueada."
            )
        else:
            view_operation(c, ep)
    with comparison:
        if result["summaries"]:
            st.caption(
                "Cuatro horas de operación más cuatro de cierre común cuando es factible. Una diferencia positiva favorece al candidato."
            )
            table = pd.DataFrame(result["summaries"])
            st.dataframe(
                table[
                    [
                        "executed_policy",
                        "degraded_steps",
                        "served_m3",
                        "unmet_m3",
                        "pump_kwh",
                        "pump_kwh_per_served_m3",
                        "energy_cost_usd",
                        "start_penalty_usd",
                        "final_m3",
                        "terminal_on",
                        "starts",
                        "peak_site_kw",
                        "blocked_steps",
                        "closure",
                    ]
                ],
                hide_index=True,
            )
            st.dataframe(
                pd.DataFrame(result["comparisons"])[
                    [
                        "reference_executed",
                        "candidate_executed",
                        "status",
                        "energy_saving_usd",
                        "reasons",
                    ]
                ],
                hide_index=True,
            )
        else:
            st.write("El escenario carece de plan validado.")
    with plan_tab:
        choices = [("Fixture conocido", known)]
        if ep:
            choices.extend(
                (f"Pronóstico emitido {time_label(p['issued_at'], c)}", p)
                for p in ep.plans
                if p.get("model") != "common-announced-closure"
            )
        index = st.selectbox(
            "Origen del plan", range(len(choices)), format_func=lambda i: choices[i][0]
        )
        view_plan(c, choices[index][1])
    with uncertainty:
        st.caption(
            "Benchmark extendido R03, tarifa frente al MILP con respaldo: 0/5 factores comparables en la semilla 42, 5/5 favorables en la 43 y 0/5 en la 44. El umbral económico queda sin identificar. Ensayo retrospectivo con datos sintéticos."
        )
        if ep:
            if result["sensitivity"]:
                st.write("**Sensibilidad retrospectiva · regla tarifaria frente a MILP**")
                st.caption(
                    "El factor cero usa demanda futura exacta. Cada factor comparte la misma realización entre las dos estrategias."
                )
                st.write(sensitivity_summary(result["sensitivity"])["description"])
                st.dataframe(
                    pd.DataFrame(result["sensitivity"])[
                        [
                            "factor",
                            "reference_executed",
                            "candidate_executed",
                            "reference_fallback_steps",
                            "candidate_fallback_steps",
                            "status",
                            "raw_costs_usd",
                            "energy_saving_usd",
                            "reasons",
                        ]
                    ],
                    hide_index=True,
                )
            fc = result["forecast"]
            m = fc["selected"]
            test = fc["by_block"]["test"][m]
            st.write(
                f"Modelo seleccionado en validación: **{m}**. Reserva de una hora: **{fc['reserve_m3'][m]:.2f} m³**. Cobertura empírica en prueba: **{test['realized_1h_coverage']:.1%}**."
            )
            st.caption(
                "El margen se aplica a cada estado previsto. La cobertura de una hora se mide por separado del cumplimiento del plan de 24 horas."
            )
            st.dataframe(
                pd.DataFrame(
                    [r for r in result["summaries"] if r["policy"] in ("milp", "reserve")]
                )[
                    [
                        "policy",
                        "energy_cost_usd",
                        "degraded_steps",
                        "violations",
                        "blocked_steps",
                        "final_m3",
                    ]
                ],
                hide_index=True,
            )
            st.dataframe(
                pd.DataFrame(test["by_horizon"])[
                    ["horizon_step", "mae_m3h", "rmse_m3h", "bias_m3h"]
                ],
                hide_index=True,
            )
            st.caption(
                "El benchmark exporta la sensibilidad retrospectiva para factores 0, 0,5, 1, 1,5 y 2. La selección de perturbación permite simular un caso específico aquí."
            )
            st.dataframe(pd.DataFrame(ep.events), hide_index=True)
        else:
            st.write(known["reason"])
    with evidence:
        st.write(
            "Caudal y altura constantes por bomba. La carga base se anuncia por hora. La realización de demanda se revela al ejecutar cada intervalo."
        )
        st.json(c.to_dict(), expanded=False)
        st.json(json.loads(result["files"]["manifest.json"]), expanded=False)
        st.download_button(
            "Descargar evidencia completa (ZIP)",
            result["zip"],
            file_name=f"agua-{result['id']}.zip",
            mime="application/zip",
        )
        for name in ("dispatch.csv", "episodes.csv", "plans.json", "forecast_metrics.json"):
            st.download_button(
                f"Descargar {name}",
                result["files"][name],
                file_name=name,
                mime="text/csv" if name.endswith("csv") else "application/json",
            )


def view_operation(c, ep):
    rows = [r for r in ep.dispatch if r["phase"] == "episode"]
    if ep.blocked_steps:
        st.warning(
            f"Episodio bloqueado durante {ep.blocked_steps * c.step_minutes} min. Se muestran los intervalos ejecutados."
        )
    if not rows:
        st.write("Sin intervalos ejecutados.")
        return
    first_fault = next(
        (i for i, r in enumerate(rows) if r["mode"] == "degraded" and "sensor" in r["reason"]), None
    )
    if first_fault is None:
        first_fault = next(
            (
                i
                for i, r in enumerate(rows)
                if r["reason"] in ("duplicate_or_out_of_order", "stale_or_future_observation")
            ),
            0,
        )
    k = st.selectbox(
        "Intervalo ejecutado",
        range(len(rows)),
        index=first_fault,
        format_func=lambda i: time_label(rows[i]["time"], c),
    )
    r = rows[k]
    a, b, d = st.columns(3)
    a.metric("Estanque al inicio", f"{r['initial_m3']:.1f} m³")
    b.metric("Demanda realizada", f"{r['actual_demand_m3h']:.1f} m³/h")
    d.metric("Tarifa", f"{r['price_usd_kwh']:.2f} USD/kWh")
    pumps = "  ·  ".join(
        f"{p.id} {'encendida' if v else 'detenida'}"
        for p, v in zip(c.pumps, r["effective"], strict=True)
    )
    st.progress(
        min(1.0, r["final_m3"] / c.tank_m3),
        text=f"{pumps} → Estanque {r['final_m3']:.1f} / {c.tank_m3:g} m³ al final",
    )
    if r["mode"] == "degraded":
        st.warning(f"Asesor bloqueado · control local por nivel. Motivo: {r['reason']}.")
    else:
        st.write(
            f"Datos vigentes · {NAMES.get(ep.policy, 'Horario fijo con anulaciones')} · {r['reason']}"
        )
    timeline = pd.DataFrame(
        {
            "Fin de intervalo": [time_label(pd.Timestamp(v["time"]) + c.step, c) for v in rows],
            "Realizado": [v["final_m3"] for v in rows],
            "Previsto": [v["forecast_next_m3"] for v in rows],
            "Mínimo": [c.min_m3] * len(rows),
            "Máximo": [c.max_m3] * len(rows),
        }
    )
    long = timeline.melt("Fin de intervalo", var_name="Serie", value_name="Volumen (m³)")
    chart = (
        alt.Chart(long)
        .mark_line(point=True)
        .encode(
            x=alt.X("Fin de intervalo:O", sort=None, axis=alt.Axis(labelLimit=90, tickCount=4)),
            y=alt.Y("Volumen (m³):Q", scale=alt.Scale(domain=[0, c.tank_m3])),
            color="Serie:N",
            tooltip=list(long.columns),
        )
    )
    st.altair_chart(chart, width="stretch")


def view_plan(c, p):
    gap = f"{p['gap']:.3%}" if p["gap"] is not None else "sin cota relativa"
    st.write(f"**{p['status']}** · gap {gap} · {p['elapsed_s']:.3f} s")
    if not p["validated"]:
        st.warning(p["reason"])
        return
    times = [time_label(t, c) for t in p["target_time"]]
    data = pd.DataFrame(
        {
            "Hora local": times,
            "P1": [r[0] for r in p["actions"]],
            "P2": [r[1] for r in p["actions"]],
            "Tarifa (USD/kWh)": p["price_usd_kwh"],
            "Potencia (kW)": p["audit"]["site_kw"],
            "Volumen previsto (m³)": p["audit"]["volumes_m3"][1:],
        }
    )
    long = data.melt(
        "Hora local", value_vars=["P1", "P2"], var_name="Bomba", value_name="Encendida"
    )
    chart = (
        alt.Chart(long)
        .mark_rect()
        .encode(
            x=alt.X(
                "Hora local:O", sort=None, axis=alt.Axis(labels=False, title="Intervalos del plan")
            ),
            y="Bomba:N",
            color=alt.Color(
                "Encendida:O", scale=alt.Scale(domain=[0, 1], range=["#e2e8ea", "#146e70"])
            ),
            tooltip=list(long.columns),
        )
    )
    st.altair_chart(chart, width="stretch")
    st.dataframe(data, hide_index=True)
