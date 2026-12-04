# Matriz de aceptación R01

Los identificadores de pruebas corresponden a funciones de [núcleo](../../tests/water/test_core.py), [operación temporal](../../tests/water/test_temporal.py) y [distribución](../../tests/water/test_delivery.py). Las salidas de ejecución y las capturas se reúnen en [evidencia](evidence/).

| ID | Comprobación ejecutable | Evidencia para revisar |
|---|---|---|
| W01 | test_w01_w02_known_day_and_conversion | Caudal, potencia, duración y costo por fila |
| W02 | Misma prueba, fixture nominal de 96 pasos | dispatch.csv y episodes.csv del demo |
| W03 | test_w03_conservation | Inventario, rebose, déficit y pérdida, incluido depósito vacío |
| W04 | test_w04_oracle | 1.024 secuencias por condición inicial, comparación de costo |
| W05 | test_w05_same_service_and_actual_closure | Todas las maniobras y costos del cierre |
| W06 | test_w06_prior_history_and_tail | Obligación inicial, arranque anterior y transición tardía |
| W07 | test_w07_infeasible; fixture de capacidad | plans.json, estado y motivo |
| W08 | test_w08_raw_status, test_w08_incumbent_and_bad_vector | Adaptador inyectado y validación del supuesto incumbente |
| W09 | test_w09_trip_exception_and_known_availability | events.jsonl del caso pump_trip |
| W10 | test_w10_w22_quality_and_expiry, test_w13_w10_degraded_and_blocked | NaN, vigencia, recuperación y pérdida de ambos sensores |
| W11 | test_w11_modify_future_leaves_forecast_and_valid_action_unchanged | Cambiar toda la demanda posterior conserva la acción validada |
| W12 | test_w12_w14_purge_reserve_metrics | Cortes UTC exactos y métricas por los 96 horizontes |
| W13 | test_w13_w10_degraded_and_blocked | Continuidad del estado y despacho de primera acción |
| W14 | test_w12_w14_purge_reserve_metrics | Cuantil, cobertura realizada y banda vacía |
| W15 | test_w15_w17_disturbances | Casos adversos y factores de sensibilidad en los tres benchmarks |
| W16 | test_w16_rejects_different_service, test_w05_same_service_and_actual_closure | Motivo de exclusión y costos brutos |
| W17 | test_w15_w17_disturbances | Generación, métricas de pronóstico y despacho repetidos |
| W18 | test_forecast.py y test_planning.py | 34 pruebas originales y CLI históricas en CI |
| W19 | test_w19_w20_cli_outside_checkout_and_immutable_exports | CI instala wheel y ejecuta demo en /tmp |
| W20 | Misma prueba más recorrido en Edge | Huellas, CSV, ZIP, reinicio de resultados y capturas |
| W21 | test_w21_elapsed_horizon_dst, test_w06_prior_history_and_tail | Transiciones de abril y septiembre en Santiago |
| W22 | test_w10_w22_quality_and_expiry | Idempotencia, expiración y huella del estado |


## R02

[Pruebas adicionales](../../tests/water/test_revision.py) para W05/W16 (fijo intervenido), W07 (diagnóstico), W10/W13 (medición externa y local), W11/W15 (sensibilidad y realización compartida), W12/W14 (ventanas exactas) y W17/W20 (procedencia exportada). W22 conserva sus pruebas de vigencia y huella. Los archivos R01 mantienen su esquema histórico.

En el cierre de R02, W11 se verificó cambiando simultáneamente la demanda aún desconocida y la carga eléctrica posterior al origen. W12/W14 reconstruyen el error de volumen de una hora desde las cuatro muestras originales. W13 comprueba cuatro horas transcurridas de operación. W05/W16 leen el resumen exportado del fijo, sus bloqueos y los conteos de comparación. W20 coteja volumen inicial y final, demanda, tarifa y estado efectivo de las bombas en Edge. [Evidencia de descarga](evidence/r02/browser/checks.json) · [Costos y decisiones diarios](evidence/r02/DAILY.csv).
