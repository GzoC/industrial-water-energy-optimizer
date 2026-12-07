# Optimizador industrial de agua y energía

R03 corrige la parada programada, la previsión tras un pico de demanda y la atribución de los costos. Tres de nueve días son comparables frente a tarifa y los tres usaron respaldo local. [Auditoría y pruebas R03](docs/water/evidence/r03/VERIFICACION.md) · [Resultados por semilla](docs/water/evidence/r03/OUTCOMES.md).

R02 permite seguir el volumen medido, el inventario físico y la fuente de cada acción. Los costos comparables corresponden a la política ejecutada, incluido su respaldo. [Resultados R02](docs/water/evidence/r02/OUTCOMES.md).

[English](README.md) · Español

El estudio de agua pronostica demanda sintética y programa dos bombas para abastecer un estanque. Puedes seguir cada decisión de 15 minutos, revisar el balance de masa y comparar costos después de reponer el inventario. El mismo paquete conserva el pronóstico diario UCI y el planificador de cargas flexibles.

```sh
uv sync --locked --extra dev --extra water
uv run --no-sync energy-forecast water demo --output reports/water-demo
uv run --no-sync energy-forecast dashboard
```

Abre **Agua y energía · Simulación** para explorar el plan, cambiar perturbaciones y descargar resultados. El benchmark extendido comprueba tres semillas con días de prueba fijados de antemano. [Resultados medidos y archivos de ejecución](docs/water/evidence/OUTCOMES.md) · [Guía técnica y guion de demostración](docs/water/GUIDE.md) · [Matriz de aceptación](docs/water/REQUIREMENTS.md).

## Estudio histórico de energía

**Planificar el consumo diario de una acería con siete días de anticipación y medir cuánto confiar en esa previsión.**

Python · pandas · SARIMA · Prophet · Streamlit · evaluación temporal

El estudio utiliza consumo real publicado por UCI: 35.040 mediciones de una acería en Corea del Sur, agregadas por fecha a 365 días de 2018. La demo es una reconstrucción histórica, no un pronóstico actual conectado a una planta.

![Plan semanal de energía y banda de incertidumbre](docs/images/forecast-desktop.png)

## Ejecutar

Con Python 3.11–3.14 y uv:

```bash
git clone https://github.com/GzoC/time_series_forecast_analysis.git
cd time_series_forecast_analysis
uv sync --locked --extra dev
uv run --no-sync energy-forecast run
uv run --no-sync energy-forecast dashboard
```

Abre http://127.0.0.1:8504. La primera orden crea los informes y directorios necesarios. También funciona `uv run python run_pipeline.py`. La demo muestra la semana posterior al último día del dataset y permite contrastar un presupuesto diario de energía con el límite superior del pronóstico. No convierte kWh en potencia ni calcula ahorros sin tarifas y restricciones operativas.

## Qué demuestra

- Comparación de referencia semanal, media del mismo día de las últimas ocho semanas, SARIMA y Prophet.
- Cuatro cortes de validación para elegir modelo, cuatro posteriores para calibrar bandas y cuatro de prueba. En cada origen solo se usan observaciones ya disponibles.
- MAE/RMSE en kWh y WAPE; fechas alineadas explícitamente, ceros admitidos y métricas por día del horizonte.
- Bandas basadas en errores anteriores, con cobertura y anchura medidas. No se afirma cobertura garantizada.
- Datos originales con hash y licencia, reportes generados por código, dependencias bloqueadas, CLI instalable y CI.

[Resultados generados](reports/RESULTS.md) · [Metodología y límites](docs/METHODOLOGY.md) · [Procedencia y licencia](data/README.md).

El modelo elegido en validación puede ser superado por otro en prueba: no se cambia la selección después de observarla. El resultado importa más que la complejidad del algoritmo. Las bandas pueden ser amplias; deben evaluarse junto con el error puntual.

## Validación y reproducción

```bash
uv run --no-sync pytest
uv run --no-sync ruff check src tests
uv run --no-sync ruff format --check src tests
uv build
```

La CI ejecuta pruebas, evaluación completa y el wheel fuera del checkout en Python 3.11/3.13. Su tarea de contenedor construye la imagen, genera informes y comprueba salud HTTP. Esto no reemplaza la revisión visual de la aplicación.

```bash
docker compose up --build
```

[Estado de implementación y evidencia](docs/IMPLEMENTATION_STATUS.md). Historial original conservado en Git; el experimento de ventas de origen no documentado permanece en el commit 266ada82b7fd25bce524667ca801a2d44290910c.

[English version](README.md)

Autor: [Gonzalo Cisterna Salinas (GzoC)](https://github.com/GzoC). Código MIT. Fuente: V E, S., Shin, C., & Cho, Y. (2021), Steel Industry Energy Consumption, UCI, DOI 10.24432/C52G8C, CC BY 4.0.

## Despacho sintético independiente

```bash
uv run --no-sync energy-forecast plan
uv run --no-sync energy-forecast dashboard
```

En el panel selecciona **Despacho sintético**. Funciona aunque no existan informes de pronóstico. Compara programación fija, heurística por tarifa y optimización discreta exacta de cinco cargas. Cada tarea tiene potencia, duración, demanda energética mínima y ventana; la capacidad se verifica en cada intervalo. No representa el perfil horario observado de la acería UCI.

El escenario nominal entrega 206 kWh flexibles en los tres métodos. Costos calculados: USD 132,62 fija, 122,48 heurística y 120,08 óptima. Reducción de costo **simulada**, USD 12,54; no es ahorro industrial ni reducción de energía. [Resultados generados](reports/planning/PLANNING.md). La sensibilidad señala que la programación nominal incumple capacidad con +20 % de carga base supuesta.

Para modificar supuestos, copia `reports/planning/scenario.json`, cambia sus datos y ejecuta:

```bash
uv run --no-sync energy-forecast plan --scenario scenario.json --output reports/custom-planning
```

Los escenarios inviables generan informe y salida 2; búsqueda sin solución por presupuesto agotado, salida 3. Una solución factible con búsqueda limitada no se denomina óptima. [Modelo, unidades y límites](docs/PLANNING.md) · [Guion de 2–3 minutos](docs/DEMO.md).

![Programación sintética verificada](docs/evidence/planning-optimal.png)
