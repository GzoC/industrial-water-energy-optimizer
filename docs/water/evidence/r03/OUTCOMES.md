# Resultados de la simulación de agua y energía

| Semilla | Planes MILP válidos / intentos | Respaldo / decisiones ejecutadas (también sobre 288 programadas) | Días comparables frente a tarifa | Diferencia eléctrica tarifa menos candidata ejecutada por día (USD) |
|---:|---:|---:|---:|---|
| 42 | 110/288 | 178/288 (61.8%), 178/288 programadas | 0/3 | Sin cifra comparable |
| 43 | 118/288 | 170/288 (59.0%), 170/288 programadas | 2/3 | día 10 milp+local_level (+0.12130645), día 20 milp+local_level (+0.43097696) |
| 44 | 114/254 | 139/253 (54.9%), 139/288 programadas | 1/3 | día 10 milp+local_level (+0.62612212) |

Los importes comparables incluyen servicio y cierre. Cada episodio con respaldo mide la combinación del asesor y el control local por nivel. Las tablas por semilla, día y política están en episodes.csv. phase_totals separa el costo eléctrico, el objetivo con maniobras, la energía, el agua servida y los precios de cada fase.

## Sensibilidad retrospectiva

- Semilla 42 · 0/5 factores comparables. Ningún par comparable. El umbral económico queda sin identificar.
  - Factor 0 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 0.5 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 1 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 1.5 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 2 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
- Semilla 43 · 5/5 factores comparables. Todos los pares comparables favorecieron a la candidata ejecutada. El umbral económico queda sin identificar.
  - Factor 0 · milp+local_level · comparable · +0.07007143 USD
  - Factor 0.5 · milp+local_level · comparable · +0.07007143 USD
  - Factor 1 · milp+local_level · comparable · +0.07007143 USD
  - Factor 1.5 · milp+local_level · comparable · +0.07007143 USD
  - Factor 2 · milp+local_level · comparable · +0.04596083 USD
- Semilla 44 · 0/5 factores comparables. Ningún par comparable. El umbral económico queda sin identificar.
  - Factor 0 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 0.5 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 1 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 1.5 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps
  - Factor 2 · milp+local_level · not_comparable · incomplete_closure, terminal_inventory_or_pumps

Se conserva cada punto ensayado. Son comparaciones eléctricas sintéticas; por sí solas no justifican una recomendación de planta.

## Diagnósticos diarios del MILP nominal

La primera causa registrada puede aparecer antes del último intervalo. Para cada plan inviable también se comprobó si algún incremento entero de bombeo podía llevar el volumen final a 66 ±2 m³. Esta condición necesaria puede fallar junto a otra restricción.

| Semilla | Día | Intentos de plan | Planes válidos | Primera causa terminal | Inviables incompatibles con 66 ±2 m³ | Pasos de respaldo | Pasos sin decisión | Cierre |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 42 | 1 | 96 | 31 | 64 | 65 | 65 | 0 | optimal |
| 42 | 10 | 96 | 36 | 60 | 60 | 60 | 0 | infeasible |
| 42 | 20 | 96 | 43 | 53 | 53 | 53 | 0 | infeasible |
| 43 | 1 | 96 | 41 | 55 | 55 | 55 | 0 | infeasible |
| 43 | 10 | 96 | 39 | 57 | 57 | 57 | 0 | optimal |
| 43 | 20 | 96 | 38 | 58 | 58 | 58 | 0 | optimal |
| 44 | 1 | 62 | 31 | 30 | 30 | 30 | 35 | incomplete |
| 44 | 10 | 96 | 42 | 54 | 54 | 54 | 0 | optimal |
| 44 | 20 | 96 | 41 | 55 | 55 | 55 | 0 | infeasible |

[Decisiones, costos y cierres por semilla, día y política (CSV)](DAILY.csv).

- [demo-42-20261207T001358Z-96c3c884ea.zip](demo-42-20261207T001358Z-96c3c884ea.zip) · manifiesto interno en `20261207T001358Z-96c3c884ea/manifest.json`.
- [benchmark-42-20261207T001406Z-7343d3c323.zip](benchmark-42-20261207T001406Z-7343d3c323.zip) · manifiesto interno en `20261207T001406Z-7343d3c323/manifest.json`.
- [benchmark-43-20261207T001656Z-c8fce2a9bb.zip](benchmark-43-20261207T001656Z-c8fce2a9bb.zip) · manifiesto interno en `20261207T001656Z-c8fce2a9bb/manifest.json`.
- [benchmark-44-20261207T002015Z-cc555b1c6a.zip](benchmark-44-20261207T002015Z-cc555b1c6a.zip) · manifiesto interno en `20261207T002015Z-cc555b1c6a/manifest.json`.
