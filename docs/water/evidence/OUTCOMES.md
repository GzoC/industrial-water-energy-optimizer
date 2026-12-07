# Resultados verificados R01

La revisión vigente es [R03, con denominadores y sensibilidad por semilla](r03/OUTCOMES.md). [Reproducción y contraste con R02](r03/VERIFICACION.md).

[Resultados corregidos R02](r02/OUTCOMES.md). Las tablas que siguen corresponden a la revisión original.

## Fixture conocido

En 24 horas el horario fijo entregó 840 m³ y terminó en 66 m³. El MILP terminó en 66 m³. Sus costos eléctricos previstos fueron 101.3292 y 99.5631 USD, respectivamente. El auditor aceptó el MILP con estado optimal y gap 0.0. Tras el cierre de cuatro horas, ambos entregaron 920 m³, terminaron en 66 m³ con ambas bombas detenidas y costaron 107.8366 y 106.0705 USD. La diferencia simulada fue 1.7661 USD frente al fijo y 2.3018 frente a la regla tarifaria. El caso de capacidad insuficiente devolvió infeasible. La demo completa tardó 6.7 s.

[Detalle de la demo](DEMO.md) · [Trayectoria de inventario](fixture-inventory.png)

## Pronóstico y lazo cerrado

Cada día de prueba se intentó con cinco políticas o variantes. Los episodios interrumpidos por la pérdida de una decisión admisible cuentan como intentados. Cada fila de la tabla corresponde a una ejecución independiente en Windows.

| Semilla | Seleccionado / MAE (m³/h) | Estacional / MAE (m³/h) | Reserva (m³) | Cobertura 1 h | Episodios de 24 h completos / intentados | Tiempo (s) |
|---:|---|---|---:|---:|---:|---:|
| 42 | ridge / 2.121 | weekly / 2.896 | 3.132 | 90.2% | 14/15 | 159.2 |
| 43 | ridge / 1.939 | weekly / 2.797 | 3.021 | 89.6% | 11/15 | 139.4 |
| 44 | ridge / 2.003 | weekly / 2.700 | 3.323 | 93.0% | 9/15 | 165.2 |

## Desempeño de las decisiones de 96 pasos

Incluye diagnósticos previos y fallos inyectados en las pruebas de estrés. El tiempo incluye formulación y resolución hasta recibir el resultado del adaptador. El informe JSON distingue las invocaciones reales al solver. Los tiempos y los incumbentes al límite pueden variar con la máquina.

| Semilla | Planes | Mediana (s) | p95 (s) | Incumbente válido | Óptimo dentro del gap |
|---:|---:|---:|---:|---:|---:|
| 42 | 1192 | 0.0059 | 0.4483 | 38.8% | 38.8% |
| 43 | 1192 | 0.0049 | 0.3960 | 35.5% | 35.5% |
| 44 | 1128 | 0.0058 | 0.4107 | 43.9% | 43.9% |

## Cuándo fue comparable la operación

- **Semilla 42.** Regla tarifaria frente a MILP nominal: 0/3 días comparables (sin diferencia acreditable USD). En sensibilidad: 0/5 factores comparables. Primer factor comparable con diferencia no favorable: sin umbral identificable. La ablación estacional/Ridge obtuvo not_comparable, con costos brutos 99.3945 y 99.8609 USD.
- **Semilla 43.** Regla tarifaria frente a MILP nominal: 2/3 días comparables (+0.1213, +0.4310 USD). En sensibilidad: 5/5 factores comparables. Primer factor comparable con diferencia no favorable: sin umbral identificable. La ablación estacional/Ridge obtuvo comparable, con costos brutos 106.6159 y 107.1569 USD.
- **Semilla 44.** Regla tarifaria frente a MILP nominal: 1/3 días comparables (+0.6261 USD). En sensibilidad: 0/5 factores comparables. Primer factor comparable con diferencia no favorable: sin umbral identificable. La ablación estacional/Ridge obtuvo comparable, con costos brutos 106.8179 y 106.6680 USD.

La regla por nivel y tarifa puede igualar o superar al MILP con pronóstico. Un plan calculado con una demanda continua puede requerir una cantidad terminal imposible con los incrementos discretos de las bombas. Esto activa el respaldo local. Las excursiones y los cierres fallidos impiden atribuir un ahorro a esos episodios. En metrics.json, cada par conserva los costos, el estado de comparabilidad y sus motivos.

## Archivos completos

Cada ZIP contiene el directorio identificado por run ID, sus planes completos, series de despacho, eventos, métricas, gráfico y manifiesto. Se comprobaron las huellas SHA-256 de los archivos y el CRC del contenedor al preparar esta entrega.

- [benchmark-42-20261203T135643Z-9508bc2970.zip](benchmark-42-20261203T135643Z-9508bc2970.zip)
- [benchmark-43-20261203T135923Z-de67079015.zip](benchmark-43-20261203T135923Z-de67079015.zip)
- [benchmark-44-20261203T140143Z-688c4c3d80.zip](benchmark-44-20261203T140143Z-688c4c3d80.zip)
- [demo-42-20261203T135642Z-3b2f84e595.zip](demo-42-20261203T135642Z-3b2f84e595.zip)
