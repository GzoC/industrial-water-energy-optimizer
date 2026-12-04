# Agua y energía · Manual técnico R01

Dos bombas alimentan un estanque que abastece a un proceso ficticio. Cada 15 minutos el asesor elige una acción. El simulador revela entonces el consumo real y actualiza el estado. Los controles del dashboard solo modifican esta simulación.

## Reproducir

Los siguientes comandos funcionan en PowerShell y en una shell POSIX desde un checkout limpio con Python 3.11–3.14 y uv. La instalación inicial necesita acceso a las dependencias. Los escenarios, el entrenamiento, el MILP y la demo funcionan después sin descargar datos.

```sh
uv sync --locked --extra dev --extra water
uv run --no-sync energy-forecast water demo --output reports/water-demo
uv run --no-sync energy-forecast water generate --seed 42 --output data/water-demo
uv run --no-sync energy-forecast water plan --scenario data/water-demo/scenario.json --output reports/water-plan
uv run --no-sync energy-forecast water benchmark --data data/water-demo --output reports/water-benchmark
uv run --no-sync energy-forecast water benchmark --mode extended --data data/water-demo --output reports/water-benchmark
uv run --no-sync energy-forecast dashboard
uv run --no-sync pytest
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv build
```

Abre el dashboard en el puerto 8504 y elige **Agua y energía · Simulación**. Cada salida de plan, demo o benchmark crea un subdirectorio con ID único. Para repetir `generate`, usa otro destino. El benchmark lee y verifica las huellas del conjunto generado. El modo rápido usa 42 y el extendido usa 42, 43 y 44 en ese orden. El límite `--solver-seconds` rige cada decisión. `--budget-seconds` limita el benchmark por semilla y se comprueba entre grupos experimentales. Los archivos `.partial` identifican ejecuciones interrumpidas e incluyen el progreso y registros de recuperación por episodio. Los códigos de salida son 0 éxito, 2 inviabilidad demostrada, 3 presupuesto agotado sin resultado válido o benchmark parcial y 4 error de entrada o ejecución.

El archivo generado `scenario.json` es el ejemplo completo de configuración. Los fixtures de [capacidad insuficiente](fixtures/infeasible-capacity.json) y [P1 indisponible](fixtures/p1-unavailable.json) admiten el mismo comando `water plan --scenario`. Cambia magnitudes con el sufijo de unidad indicado. Los campos omitidos toman el valor de referencia. `announced_intervals` permite suministrar toda la trayectoria con timestamp, demanda, tarifa, disponibilidad, pérdidas y capacidad de cada intervalo. `initial_on`, `initial_age_minutes` y `prior_starts_utc` permiten ensayar una transición con historia. `fixed_actions_by_local_slot` sustituye el patrón horario con una acción por franja local.

## Balance y decisión económica

La potencia se calcula como ρ g (Q/3600) H /(1000 η). P1 y P2 entregan 40 m³/h con altura equivalente de 30 m y eficiencias de 0,70 y 0,62. La potencia media conjunta se suma a la carga base. El límite de referencia es 36 kW. El modelo supone caudal y altura constantes, incluso en paralelo. Un intervalo con P1 entrega 10 m³. A las 00:00 del fixture, con 66 m³ iniciales y demanda de 20 m³/h, quedan 71 m³. P1 usa 1,167857 kWh y cuesta 0,093429 USD a 0,08 USD/kWh. La base de 18 kW cuesta otros 0,36 USD.

El plan asigna dos estados binarios de marcha, dos arranques y dos paradas por intervalo. Una igualdad relaciona el bombeo acumulado de dos intervalos consecutivos con la acción. Al sumar inventario inicial y restar demanda y pérdidas acumuladas se recupera V[t]. Esta coordenada permite redondear hacia dentro las cotas acumuladas a los múltiplos alcanzables cuando ambas bombas entregan el mismo volumen por paso. El MILP usa matrices dispersas, disponibilidad y límite eléctrico en cada fila, restricciones de transición, marcha/detención mínima y ventanas móviles de arranques. Incluye obligaciones anteriores y prohíbe una transición final cuya duración quede incompleta.

Todos los estados permanecen dentro de 24–108 m³ en el plan nominal y el último debe quedar a ±2 m³ de 66. En el plan con reserva se estrecha la banda futura en R por ambos lados. El objetivo incluye electricidad de base y bombas más 0,01 USD sintéticos por arranque. El CSV y los planes separan estos componentes. La energía se expresa en kWh y el agua en m³. Desplazar el horario puede cambiar el costo y la elección de bomba puede cambiar la energía por m³.

El adaptador de SciPy conserva estado, mensaje, tiempo, gap y cota cuando están disponibles. Solo acepta un vector si la auditoría reconstruye las transiciones, potencia, balance, límites, duraciones, ventana y costo dentro de las tolerancias. `optimal` usa el gap solicitado, `feasible_limit` conserva un incumbente validado, `unknown` identifica falta de incumbente por límite, `infeasible` expresa una prueba de imposibilidad y `error` señala un fallo o inconsistencia. Las comprobaciones algebraicas previas también pueden demostrar inviabilidad. [Interfaz de SciPy y HiGHS](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html).

## Pronóstico, calidad y experimentos

El generador añade efecto de calendario, innovaciones correlacionadas y ruido de demanda. Genera la carga eléctrica por separado. El pronóstico UCI diario permanece en su propio estudio. Ocho días de calentamiento preceden a cuatro bloques de 60/20/20/20 días transcurridos. En cada uno se purgan orígenes cuyos 96 objetivos cruzarían su fin. El informe registra los extremos UTC exactos. El ajuste usa orígenes horarios, mientras selección, calibración y prueba usan todos los orígenes completos a 15 minutos. El conjunto de objetivos cubre el bloque de prueba completo.

Ridge directo combina el perfil anunciado y calendario del objetivo con retardos diarios/semanales y observaciones completadas al origen. El escalador se ajusta con entrenamiento. El MAE de selección decide entre las referencias diaria/semanal y Ridge. La reserva es el cuantil empírico 0,90 con método `higher` del error absoluto acumulado de una hora en calibración, para cada modelo congelado. El informe entrega MAE, RMSE, sesgo, WAPE, error de volumen, desglose por horizonte y demanda y cobertura observada. WAPE es nulo cuando la demanda total es cero. Una cobertura marginal de una hora admite fallos en la trayectoria de 24 horas. [Evaluación temporal y variables retardadas de scikit-learn](https://scikit-learn.org/stable/auto_examples/applications/plot_time_series_lagged_features.html).

El horario fijo sigue el calendario local. Las reglas por nivel conservan el estado entre umbrales. La tarifaria eleva su banda de P1 a 80–100 m³ durante el tramo barato. El MILP utiliza un pronóstico a cada origen y ejecuta solo la primera acción. Todos pasan por un supervisor de cuatro combinaciones que comprueba potencia, disponibilidad, maniobras y volumen previsto. Conserva la propuesta admisible. En una anulación minimiza distancia al objetivo, después cambios y finalmente desempata por orden de acciones. Cada recomendación lleva ID, origen UTC, vencimiento y huella del estado y la medición. La recepción repetida de un ID carece de efecto. Los eventos distinguen asesor bloqueado, control local degradado, trip y episodio bloqueado. Con medición local válida, el respaldo usa nivel y perfil anunciado. Si también falta esa medición, el episodio termina y se contabilizan los intervalos pendientes.

La simulación registra agua bombeada, requerida, servida, pérdida físicamente disponible, déficit, rebose y excursiones operativas. Cada fila cubre un intervalo semiabierto. Las tarifas se obtienen del reloj `America/Santiago`; los pasos internos transcurren en UTC aun al cambiar la hora. La caída imprevista de una bomba puede interrumpir su marcha mínima y deja un evento explícito.

El benchmark intenta cinco políticas/variantes en cada uno de los días 1, 10 y 20. Repite la ablación del pronóstico en el día central. Allí también ensaya ventanas de cuatro horas con tarifa plana, subestimación, pico, caída de bomba, incremento de base, fuga, obsolescencia, pérdida doble y presupuesto agotado. El ensayo de sensibilidad construye pronósticos con error escalado 0 / 0,5 / 1 / 1,5 / 2 sobre la misma realización. El factor cero es un oráculo retrospectivo. El ensayo etiqueta estos accesos al futuro y los mantiene fuera del predictor implementable.

## Equivalencia y trazabilidad

Después de cada episodio comparado se anuncia un servicio adicional de cuatro horas a todas las políticas, con el perfil de demanda, carga y tarifa del escenario. Esta continuación sintética se reserva para el cierre y no alimenta el entrenamiento. Un mismo MILP busca reponer inventario y terminar con ambas bombas detenidas. Cada paso del cierre usa el simulador y se factura. Se exige igualdad de duración, origen, demanda, pérdidas y condiciones exógenas, servicio íntegro, ausencia de infracciones y equivalencia terminal. Una estrategia que se detuvo antes conserva sus costos brutos. Un cierre imposible o inventarios finales incompatibles producen `not_comparable` y diferencia económica nula en JSON. Ante datos continuos, los incrementos discretos de 10 m³ pueden impedir llegar a la banda terminal. Los resultados conservan esos casos. Un déficit o excedente de inventario no se monetiza.

Las capas están en `src/energy_forecast/water/`. `contracts` define configuración, observación física e intervalos. `forecasting` separa entrenamiento y emisión. `optimization` arma el MILP y `validation` reconstruye el resultado mediante `simulation`. `policies` y `control` producen y supervisan acciones. `comparison` y `evaluation` calculan servicio y equivalencia. `reporting` publica por run ID, con SHA-256, versiones, CPU y parámetros. La CLI y Streamlit invocan esos servicios. El ZIP del panel contiene los datos de su ejecución. Los planes contienen estado inicial, pronóstico, horizonte, acciones y auditoría, y el despacho registra la acción efectiva y las obligaciones que resultan de ella.

## Demostración de tres minutos

1. **0:00–0:45.** Abre la vista de agua, usa el escenario nominal y ejecuta. Recorre dos intervalos para mostrar demanda, tarifa y balance del estanque.
2. **0:45–1:30.** En Plan, muestra encendidos de P1/P2, potencia y gap. En Comparación, contrasta la regla tarifaria y MILP, revisando el cierre y el agua servida.
3. **1:30–2:15.** En Incertidumbre, muestra el error fuera de muestra, la reserva y los intervalos degradados. El selector de sensibilidad calcula comparaciones retrospectivas.
4. **2:15–3:00.** Ejecuta Sensor obsoleto y después Capacidad inviable. Revisa el motivo de bloqueo y descarga el despacho para reconstruir un intervalo.

En entrevista, explica qué dato conocía el controlador cuando decidió. El ML estima demanda. El MILP programa bombeo sujeto a almacenamiento, potencia y maniobras. El simulador revela servicio y costo realizados. Un inventario final más bajo exige cerrar físicamente la comparación. Los resultados describen este laboratorio. Aplicarlos a una planta requeriría mediciones, curvas hidráulicas, contrato eléctrico y autoridad de mando verificadas. La tarifa es sintética y el modelo no dimensiona protecciones, presiones ni transitorios. [Contexto de redes hidráulicas de la EPA](https://www.epa.gov/water-research/epanet).


## Correcciones R02

La carga base se conoce al inicio y permanece constante durante ese intervalo. El asesor y el supervisor usan volumen medido, fecha, calidad, disponibilidad, estado de bombas e historial de maniobras. El simulador conserva su inventario físico independiente. El respaldo recibe su propia medición local. Un paso degradado por medición externa inválida deja vacío el pronóstico emitido.

La sensibilidad retrospectiva conoce la demanda realizada. El pico se suma durante los cuatro intervalos de perturbación dentro del episodio. Después continúa la serie retenida sin pico. Se aplica primero el sesgo al pronóstico de referencia y se escala su error respecto a esa trayectoria. Para factores mayores que uno se recorta la demanda resultante en cero. Entrenamiento y métricas requieren una cadencia que divida exactamente 60 minutos. El plan físico también admite otras cadencias compatibles con las duraciones de maniobra.

En planes R02, model conserva la fuente emitida, reference_model identifica la predicción de partida y experimental_model la elección del experimento. phase identifica servicio (episode) o cierre (closure). forecast_source distingue fixture, cierre, operación y oráculo. En los intervalos de servicio, initial_m3 es el volumen físico inicial y observed_volume_m3 es el externo. episodes.csv separa magnitudes en phase_totals y resume decisiones intentadas, ejecutadas, anuladas y degradadas. En estrés de tarifa plana el cierre recupera el perfil anunciado habitual. El diagnóstico terminal_lattice incluye el incremento y candidatos de inventario alrededor del objetivo para bombas con igual caudal. Las diferencias de costo se publican solo tras comprobar servicio, maniobras, duración e inventario equivalentes.

Desde un clon limpio, instala el lock y ejecuta las siguientes instrucciones. Para recuperar una semilla usa el mismo conjunto de entrada y elige 42, 43 o 44 con --only-seed.

```sh
uv run --no-sync energy-forecast water generate --seed 42 --output var/r02-input
uv run --no-sync energy-forecast water demo --output var/r02-demo
uv run --no-sync energy-forecast water benchmark --data var/r02-input --mode extended --output var/r02-benchmark
uv run --no-sync python scripts/water/package_evidence.py var/r02-demo var/r02-benchmark --output docs/water/evidence/r02
```

Para reproducir únicamente la semilla 44 desde el mismo conjunto base:

```sh
uv run --no-sync energy-forecast water benchmark --data var/r02-input --only-seed 44 --output var/r02-seed44
```

La comprobación en Edge usa un servidor local en el puerto 8522. En Windows, con Edge instalado, inicia `uv run --no-sync energy-forecast dashboard --port 8522` en una terminal. En otra, desde el directorio del proyecto:

```powershell
uv pip install --python .venv/Scripts/python.exe playwright
.venv/Scripts/python -X utf8 scripts/water/check_browser.py
.venv/Scripts/python -X utf8 scripts/water/verify_download.py
```

La primera prueba registra escritorio, móvil, datos obsoletos y escenario inviable. La segunda comprueba el ZIP descargado, la integridad de sus archivos y un intervalo de operación contra el CSV. En DAILY.csv, los conteos de comparación corresponden a todos los pares de políticas de ese día en los que participó la fila. La tabla principal de OUTCOMES usa únicamente el par regla tarifaria frente a MILP nominal.

En la semilla 43, el ensayo de tarifa plana con MILP nominal facturó USD 11,96975 durante las cuatro horas de servicio a 0,14 USD/kWh. El cierre común añadió USD 8,52086 con el perfil anunciado de 0,08 y 0,14 USD/kWh. La electricidad sumó USD 20,49061. El objetivo, que también contabiliza las maniobras, fue USD 20,51061.
