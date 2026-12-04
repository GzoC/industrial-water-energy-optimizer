# Estado de construcción R01

## A · Inspección del 3 de diciembre de 2026

La carpeta de entrega contenía únicamente un Git sin commits en `master`, sin remotos ni archivos de usuario. Se importó el historial de `GzoC/time_series_forecast_analysis` desde su rama principal en `f70ee12609ba8a1be1e4deb537687e3b221dc7ed`. No había archivos AGENTS.md en el checkout. El nuevo repositorio privado es `GzoC/industrial-water-energy-optimizer`, rama `main`. Se conserva la licencia MIT.

El paquete expone el estudio UCI diario y el despacho sintético de cinco cargas. El tercer estudio vive en `energy_forecast.water`. Comparte CLI y navegación. La demanda de agua, la carga base y la tarifa tienen procedencia sintética propia.

Windows, Python 3.14.5, instalación desde el lock. Ruff y formato originales correctos. La CLI de despacho reprodujo USD 120,08. El informe histórico y pytest se iniciaron antes de modificar el paquete. Los resultados locales temporales quedan en `var/baseline`.

## Contratos y entregas

La configuración versionada define magnitudes con unidades y dos bombas. Cada transición parte de un estado UTC con volumen, duración e historia de maniobras. Las series anunciadas pertenecen al planificador. El simulador recibe por separado la realización. Cada plan económico requiere una reconstrucción independiente de todo el recorrido. Se conserva el resultado bruto del solver.

Orden de trabajo: núcleo determinista y W01–W08, predicción y control cerrado, CLI e interfaz, benchmark y evidencia. Para reanudar, revisar este registro y `git status --short --branch`. Primera puerta: `uv run --no-sync pytest tests/water`.

## B · Núcleo determinista

Baseline confirmado: 34 pruebas históricas y MAE UCI de 602,04 kWh/día. El nuevo núcleo supera 22 casos de pytest, incluidos W01–W08, reconstrucción económica y enumeración exhaustiva de dos pequeños escenarios. El fixture entregó 840 m³, terminó en 66 m³ y tuvo 12 y 3 arranques. En la primera ejecución del MILP de 96 pasos HiGHS informó óptimo, gap 0 y objetivo de USD 99,61305069. El depósito usa una coordenada equivalente de volumen acumulado bombeado que permite estrechar cotas a los múltiplos físicos de 10 m³ cuando los dos caudales son iguales.

Siguiente entrega: pronóstico temporal, controlador, pruebas de calidad y evaluación comparada.

## C · Predicción y operación temporal

El generador produce 128 días incluidos ocho de calentamiento. Se entrenó Ridge directo y se comparó con las referencias diaria y semanal. Se implementaron calibración, bucle de 15 minutos, supervisor, caducidad, cierre físico y evaluación en días 1/10/20. Pasaron los nueve casos temporales nuevos: aislamiento del futuro, cortes, reserva, fallo de bomba, vigencia, idempotencia, anomalías, reproducibilidad y cambios de hora. La primera demo ejecutó un día determinista, el diagnóstico inviable y dos ventanas de cuatro horas. El benchmark extendido se lanzó desde el conjunto generado con seed 42 y está en verificación.

Para reproducir: generar con energy-forecast water generate --seed 42 --output data/water-demo en un destino nuevo y ejecutar energy-forecast water benchmark --data data/water-demo --mode extended --output reports/water-benchmark. Cada salida lleva ID y manifiesto. Próxima puerta: UI, empaquetado, evidencia de las tres semillas y revisión final.

## D · Producto y verificación

La tercera vista usa los mismos servicios de optimización y simulación que la CLI. Permite descargar el despacho, planes, métricas y un ZIP completo. Se añadieron perfiles por intervalo y arranques previos configurables, diagnóstico inviable, fixture de indisponibilidad, ejecución desde wheel en CI y copia de recuperación por episodio. La primera evaluación de las tres semillas finalizó. La evidencia de entrega se regenera desde este incremento. Siguiente comando: energy-forecast water benchmark --data var/final-data --output var/final-benchmark --mode extended.

## Verificación y evidencia

En Windows pasaron 67 pruebas (34 originales y 33 del módulo), Ruff y formato. uv build creó wheel y sdist. GitHub Actions verificó el software 95df356 en Ubuntu con Python 3.11 y 3.13, incluida la demo desde la rueda instalada fuera del checkout, más build y health check de Docker. [Ejecución de CI](https://github.com/GzoC/industrial-water-energy-optimizer/actions/runs/47121027891).

Edge 158 comprobó el dashboard de 1440×1000 y 390×844, descarga CSV, cambio de configuración, invalidación de datos anteriores y estados nominal, degradado e inviable. [Capturas y comprobaciones](evidence/browser/). El informe [OUTCOMES](evidence/OUTCOMES.md) identifica cada ejecución publicada y sus archivos completos. El primer archivo extendido de entrega corresponde a seed 42. Se están incorporando las otras dos semillas de la misma ejecución.

## Parada solicitada por cuota

La ventana de cinco horas de Codex alcanzó el 95 % consumido (5 % disponible). Se guardaron y publicaron la demo, las pruebas, la interfaz, documentación, capturas y los archivos finales verificados de las semillas 42 y 43. La semilla 44 seguía en ejecución independiente al observar el umbral. Run 20261203T140143Z-688c4c3d80, 37 episodios registrados y 1843 intervalos guardados. Su directorio local es var/final-benchmark/.20261203T140143Z-688c4c3d80.partial, que pierde el punto inicial y el sufijo .partial cuando se completa. Allí quedan progress.json y los registros por episodio. Para terminar la entrega desde esta carpeta, comprobar si existe el manifest.json final, ejecutar .venv/Scripts/python -X utf8 var/publish_evidence.py y subir la evidencia resultante. No repetir el benchmark si existe el manifiesto. La verificación adicional del ZIP interactivo se lanzó con var/verify_download.py; checks.json registra únicamente las comprobaciones terminadas. Los artefactos locales están bajo var/ en esta misma carpeta de proyecto.

## R02 · 4 de diciembre

Base a21ff816. Se recuperó y verificó el ZIP original de 44 junto a los R01 de 42 y 43. R02 separa medición externa, sensor local y estado físico, escala errores después de perturbar la trayectoria, conserva la procedencia del plan y desglosa decisiones, cierres y diagnósticos. Verificación y evidencia R02 en curso.

### Parada R02 por cuota

Con 5 % disponible se guardó la revisión. En Windows pasaron 74 pruebas, Ruff y formato. La instalación bloqueada, build, regresión histórica UCI (MAE 602,04 kWh) y despacho de cargas (USD 120,08) finalizaron. La CI de 1de6f9b pasó, incluida la demo desde la rueda fuera del checkout. Se archivó la demo R02. Los tres benchmarks se lanzaron concurrentemente en var/r02-benchmark; al último control tenían 13, 10 y 13 episodios registrados. Los tiempos de esta tanda incluyen contención de CPU. El recorrido en Edge y el cotejo del ZIP quedaron en verificación.

Al reanudar, inspeccionar los manifiestos completos, ejecutar el empaquetado versionado descrito en GUIDE y comprobar las tres filas de la tabla. Verificar el resultado de scripts/water/check_browser.py y verify_download.py y la evidencia de la fila del panel. Revisar el cierre de todos los criterios del encargo, incluida causalidad eléctrica y lectura de resúmenes exportados, antes de declarar R02 finalizada.

### Verificación de los hallazgos R02

Se reprodujo R01 desde una extracción de los módulos de `a21ff816`. Con 25 y 66 m³ medidos, la regla activaba (0,0) en ambos casos. En R02 activa (1,1) y (0,0), respectivamente, y el balance parte en ambos de 66 m³. Al modificar la demanda desconocida desde el origen y la potencia de los intervalos posteriores, se conserva la primera recomendación MILP validada. La potencia del intervalo en curso está disponible al inicio y se mantiene durante los 15 minutos.

En el noveno paso de la semilla 42, el oráculo antiguo daba 21,7902 m³/h frente a 51,7902 realizados en el pico y 17,4322 frente a 21,7902 con subestimación. En R02 el factor cero reproduce la realización perturbada y el factor uno reproduce el pronóstico del escenario. La prueba recorre también los objetivos futuros a ambos lados del pico.

Se leyó el ZIP R01 de la semilla 43. Los 175 planes de sensibilidad llevaban la etiqueta ridge, incluidos los cierres. En los planes R02 se puede seguir por ID el origen operativo, retrospectivo o de cierre. El fijo personalizado R01 conservaba la etiqueta fixed pese a 92 pasos sin decisión. El resumen CSV corregido identifica fixed_with_overrides y mantiene el número de pasos bloqueados. El fijo nominal conserva su atribución original.

La configuración de 45 minutos generaba métricas rotuladas 1h en R01. En R02 el pronóstico la rechaza antes del ajuste y el planificador físico conserva una solución válida. En la cadencia nominal, una prueba reconstruye el MAE de volumen para una hora con cuatro muestras y mide cuatro horas efectivas en la ventana de operación.

El fixture de demanda conocida conservó sus 840 m³ y terminó en 66 m³. El MILP dio un objetivo de USD 99,61305 con gap cero. Después del cierre físico, las facturas simuladas del horario fijo y del MILP fueron USD 107,83658 y 106,07048. La diferencia de electricidad fue USD 1,76610. Esta comparación usa demanda conocida durante todo el plan.

### Cierre de R02 · 4 de diciembre de 2026

Software evaluado en `b1c50269bb657f01a620ad69797d803b9bf24d14`. En el cierre se corrigió el tipo numérico del volumen previsto en el CSV y la asociación entre los planes del fixture, los episodios del panel y sus comparaciones. Los cuatro manifiestos de entrega identifican ese mismo commit. La marca de cambios locales comprende archivos de verificación y documentación. Se comparó el SHA-256 de cada uno de los 13 archivos del módulo de agua contra los cuatro manifiestos y se comprobó que el código fuente coincide con ese commit.

Se ejecutaron en serie las semillas 42, 43 y 44, con 18 grupos por semilla. Tardaron 224,79, 174,63 y 202,74 s respectivamente en Windows. Los 45 episodios diarios intentados están en [DAILY.csv](evidence/r02/DAILY.csv). Los archivos CSV y JSON permiten reconstruir los conteos y los costos por fase. De los 175 planes del experimento de sensibilidad de la semilla 43, se distinguen ahora 160 planes retrospectivos y 15 de cierre anunciado. La tabla por semilla y día, los cuatro ZIP finales y las rutas internas de sus manifiestos están en [OUTCOMES](evidence/r02/OUTCOMES.md).

En Windows, Python 3.14.5, pasaron 77 pruebas, Ruff y formato (30 archivos). Se construyeron wheel y sdist. La demo desde la rueda instalada en un entorno aislado, con el directorio temporal del sistema como carpeta de trabajo, terminó con código 0. El dashboard se verificó en Edge 158 tanto en escritorio como en móvil. El ZIP descargado pasó CRC y las huellas del manifiesto. El CSV del botón fue idéntico al del ZIP. Se cotejaron el volumen inicial, la demanda, la tarifa, los estados de bombas y el volumen final del intervalo seleccionado. [Resultado del navegador](evidence/r02/browser/checks.json). En Ubuntu pasaron Python 3.11/3.13, regresiones históricas, instalación de rueda fuera del checkout y la comprobación del contenedor. [CI del software evaluado](https://github.com/GzoC/industrial-water-energy-optimizer/actions/runs/47400169651).

Comandos de cierre desde el checkout:

```powershell
uv sync --locked --extra dev --extra water
uv run --no-sync pytest
uv run --no-sync ruff check src tests scripts/water
uv run --no-sync ruff format --check src tests scripts/water
uv build
uv run --no-sync energy-forecast run --output var/r02-uci
uv run --no-sync energy-forecast plan --output var/r02-loads
uv run --no-sync energy-forecast water generate --seed 42 --output var/final-data
uv run --no-sync energy-forecast water demo --output var/r02-release-demo
uv run --no-sync energy-forecast water benchmark --mode extended --data var/final-data --output var/r02-release-benchmark
uv run --no-sync python scripts/water/package_evidence.py var/r02-release-demo var/r02-release-benchmark --output docs/water/evidence/r02
```

Se conservan los ZIP R01 y la demo intermedia de R02. Para reproducir el clic de descarga o una única semilla, véase [GUIDE](GUIDE.md). La conclusión económica se limita a tres pares diarios comparables de nueve. En esos tres días hubo respaldo local. Los resultados miden la estrategia híbrida en simulación y requieren validación de mediciones, hidráulica y tarifa antes de emplearlos como recomendación de planta.
