# Resultados R02

| Semilla | Planes MILP válidos / intentos | Respaldo en los tres días (pasos) | Días comparables frente a tarifa | Diferencia eléctrica a favor de la política ejecutada (USD) |
|---:|---:|---:|---:|---|
| 42 | 110/288 | 178 | 0/3 | Sin cifra comparable |
| 43 | 118/288 | 170 | 2/3 | día 10 (+0.1213), día 20 (+0.4310) |
| 44 | 114/254 | 139 | 1/3 | día 10 (+0.6261) |

Los importes comparables incluyen servicio y cierre. Cada episodio con respaldo mide la combinación del asesor y el control local por nivel. Las tablas por semilla, día y política están en episodes.csv. phase_totals separa el costo eléctrico, el objetivo con maniobras, la energía, el agua servida y los precios de cada fase.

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

- [demo-42-20261204T184035Z-cb4f9d48e6.zip](demo-42-20261204T184035Z-cb4f9d48e6.zip) · manifiesto interno en `20261204T184035Z-cb4f9d48e6/manifest.json`.
- [benchmark-42-20261204T184035Z-b832e2f129.zip](benchmark-42-20261204T184035Z-b832e2f129.zip) · manifiesto interno en `20261204T184035Z-b832e2f129/manifest.json`.
- [benchmark-43-20261204T184421Z-76c67538d3.zip](benchmark-43-20261204T184421Z-76c67538d3.zip) · manifiesto interno en `20261204T184421Z-76c67538d3/manifest.json`.
- [benchmark-44-20261204T184716Z-785a676c7e.zip](benchmark-44-20261204T184716Z-785a676c7e.zip) · manifiesto interno en `20261204T184716Z-785a676c7e/manifest.json`.
