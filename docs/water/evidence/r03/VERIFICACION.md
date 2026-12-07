# Auditoría R03 del optimizador de agua y energía

Base auditada `f891d772bafe020af0572c2d5de855bba6bd896e`. Software evaluado `e2c6b8148f589b44d1e2235ac8d6272d2cc1927c`. Las pruebas, los informes y los resultados se entregan en la rama `codex/agua-energia-r03`. La versión del controlador congelado es `water-direct-v2`.

| Hallazgo | Reproducción sobre la base | Comprobación R03 |
|---|---|---|
| Parada programada | P1 con 60 min en marcha. HiGHS encontró una solución y el auditor declaró un disparo. La CLI terminó con código 4. | La CLI devuelve 0. Ambas bombas permanecen detenidas en los cuatro intervalos, con cero arranques y 66 m³ finales. Una obligación mínima pendiente hace inviable la parada anunciada. Ante una caída física posterior a una orden de marcha admisible, se interrumpe el bombeo y se registran el disparo y la marcha mínima incumplida cuando corresponde. |
| Disponibilidad del modelo | Con el mismo historial en el día 20, dos entrenamientos dieron 13,656738 y 13,264230 m³/h al cambiar realizaciones posteriores. | El modelo congelado, incluidos los estacionales y la reserva, admite su primer origen a las 03:00 UTC del 24 de abril de 2025. Rechaza el intervalo inmediatamente anterior. Al cambiar datos futuros y reentrenar, se conservan la primera previsión y la recomendación del MILP. Los bloques internos mantienen sus fechas originales. |
| Pico de demanda | En el intervalo 8 el consumo aumentó de 21,790205 a 51,790205 m³/h. Ambas previsiones del intervalo 9 eran 22,108170 m³/h. | El intervalo 8 mantiene su previsión previa al pico. En el 9, Ridge entrega 37,459505 m³/h, igual al contraste independiente que cambia solo la observación 8. Se comprueban la salida de la ventana de una hora, el aislamiento entre políticas y corridas y los factores retrospectivos 0 y 1. |
| Control negativo de la demo | Con el mismo escenario de cuatro pasos y objetivo de USD 1,63685714, las formas implícita y explícita devolvían 0 y 4. | Ambas devuelven 0 con el mismo recorrido físico. Con demanda y carga base cero, el caso nominal también pasa y el control independiente sigue siendo inviable. Un fallo del adaptador sí devuelve 4 y conserva su motivo. |
| Atribución económica | El Markdown R02 omitía el día y el uso del respaldo local en un par favorable de USD 0,12130645. | El día 10 de la semilla 43 identifica a la candidata ejecutada como `milp+local_level`, indica sus pasos de respaldo, y presenta los costos y la diferencia obtenidos del mismo registro que JSON y CSV. Las exclusiones conservan los costos brutos y su causa. |

[Reproducciones previas](antes.txt) · [Regresiones automatizadas](../../../../tests/water/test_r03.py) · [Resultados, denominadores y factores individuales](OUTCOMES.md) · [Cotejo independiente por semilla y día](contraste.json).

## Resultados físicos y económicos

En el escenario conocido se sirvieron 840 m³ en 24 h, con 66 m³ al terminar el plan MILP. Tras el cierre común, fijo y MILP sirvieron 920 m³ y pagaron USD 107,83658 y 106,07048 respectivamente. Los nueve ensayos diarios mantuvieron los resultados nominales de R02. El verificador cotejó 174 filas de comparaciones entre JSON, CSV y Markdown.

En el día 10 de la semilla 43 se reconstruyeron USD 107,27817247 para la regla tarifaria y USD 107,15686602 para la candidata, con 57 pasos locales. En el día 1 de la semilla 42 se reconstruyeron USD 108,36238233 y 108,44074178, respectivamente. Este último par quedó excluido por servicio o restricciones. En sensibilidad retrospectiva las semillas 42 y 44 tuvieron 0/5 factores comparables y la 43 tuvo 5/5 favorables. El umbral económico queda sin identificar.

En el pico de la semilla 42 la adaptación de Ridge cambió las decisiones del MILP. El costo bruto pasó de USD 7,74251 a 7,46222 y el inventario final de 90,97933 a 60,97933 m³. Los intervalos locales bajaron de 10 a 9 tanto para MILP como para reserva. En la semilla 43 subieron de 11 a 12 para ambos. En el ensayo de caída de bomba desapareció una incidencia de parada anunciada para tarifa en 42 y para MILP y reserva en 43. La semilla 44 mantuvo las magnitudes de episodio cotejadas. El JSON de contraste detalla los intervalos con previsiones distintas, los costos por fase y el motivo por el que se excluyó cada par.

## Instalación y verificaciones

Windows, Python 3.14.5, dependencias de ejecución fijadas en `uv.lock`. La suite completa registró 84 pruebas aprobadas. Ruff comprueba `src`, `tests` y `scripts/water`. El build generó wheel y sdist. En un entorno virtual nuevo fuera del checkout, la demo instalada desde la rueda terminó con código 0, óptimo nominal y control negativo inviable. La CLI UCI reprodujo el MAE diario de 602,04 kWh y la de despacho independiente dio USD 120,08. [Registro de pruebas](suite.xml) · [Rueda instalada](wheel.json).

En Edge se ejecutaron los casos nominal, degradado e inviable y se abrió la vista de incertidumbre. Se cotejaron inventario inicial y final, demanda, tarifa y estados de las bombas con los valores mostrados. El CSV descargado coincide byte por byte con las 480 filas del ZIP. Se verificaron CRC y hashes del manifiesto y se guardaron capturas de escritorio y móvil. [Registro del navegador](browser/checks.json).

```sh
uv sync --locked --extra dev --extra water
uv run --no-sync pytest -q --basetemp=var/r03-pytest-local
uv run --no-sync ruff check src tests scripts/water
uv run --no-sync ruff format --check src tests scripts/water
uv build --out-dir var/r03-dist
uv run --no-sync energy-forecast run --output var/r03-uci
uv run --no-sync energy-forecast plan --output var/r03-loads
uv run --no-sync energy-forecast water generate --seed 42 --output var/r03-data
uv run --no-sync energy-forecast water demo --output var/r03-demo
uv run --no-sync energy-forecast water benchmark --mode extended --data var/r03-data --output var/r03-benchmark
uv run --no-sync python scripts/water/package_evidence.py var/r03-demo var/r03-benchmark --output docs/water/evidence/r03
uv run --no-sync python scripts/water/verify_revision.py var/r02-release-benchmark var/r03-benchmark docs/water/evidence/r03/contraste.json
```

Para reconstruir el contraste desde otro checkout, extraer los tres ZIP de benchmark R02 a `var/r02-release-benchmark` y los tres ZIP R03 a `var/r03-benchmark`, conservando las subcarpetas internas. El verificador recalcula el costo de servicio y cierre a partir de la potencia de sitio multiplicada por 0,25 h y por la tarifa de cada intervalo. Coteja los pares del Markdown con las exportaciones CSV y JSON.

La demanda de agua, la carga, la tarifa y las diferencias económicas son sintéticas. El histórico UCI pertenece al estudio separado de energía eléctrica. Los ensayos retrospectivos no establecen un umbral aplicable a planta.
