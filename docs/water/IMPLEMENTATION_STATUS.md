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
