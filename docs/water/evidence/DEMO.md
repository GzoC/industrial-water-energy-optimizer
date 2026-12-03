# Resultados de simulación

Ejecución `20261203T135642Z-3b2f84e595` · demo. Datos y tarifas sintéticos.

Intervalos ejecutados (incluido cierre): 480. Planes registrados: 34.

| Caso | Política | Agua servida (m³) | Inventario final (m³) | Electricidad (USD) | Pasos bloqueados |
|---|---|---:|---:|---:|---:|
| known_fixture nominal  | fixed | 920.00 | 66.00 | 107.8366 | 0 |
| known_fixture nominal  | level | 920.00 | 66.00 | 108.6820 | 0 |
| known_fixture nominal  | tariff | 920.00 | 66.00 | 108.3723 | 0 |
| known_fixture nominal  | milp | 920.00 | 66.00 | 106.0705 | 0 |
| interactive_4h nominal  | milp | 91.88 | 54.12 | 7.2359 | 0 |
| interactive_4h stale_sensor  | milp | 91.88 | 64.12 | 7.3293 | 0 |

## Comparabilidad

| Referencia | Candidato | Resultado | Diferencia de costo eléctrico (USD) | Motivo |
|---|---|---|---:|---|
| fixed | milp | comparable | 1.766101382488472 |  |
| tariff | milp | comparable | 2.301808755760362 |  |

Las cifras incluyen los intervalos de cierre ejecutados. La penalización por maniobra se informa por separado en episodes.csv. Una comparación sin equivalencia conserva únicamente costos brutos.
