# Trading Data Analysis Platform

Plataforma en Python que convierte tick data en velas OHLCV, calcula indicadores multi-activo sin información del futuro, ejecuta un backtest vectorizado, lo concilia contra un motor de portafolio orientado a eventos y verifica todo con una suite de 28 tests.

Proyecto final del Mes 1 de un plan de estudio de 15 meses en trading algorítmico con machine learning, basado en validación rigurosa y evidencia.

---

## Qué hace

```mermaid
flowchart LR
    A[Ticks] --> B[OHLCV 5min y 1h]
    B --> C[Indicadores]
    C --> D[Contexto 1h]
    D --> E[Señales]
    E --> F[Backtest vectorizado]
    F --> G[Portafolio OOP]
    F --> H[Reporte]
    G --> I[Conciliación]
    F --> I
```

1. **Ingesta:** 1M de ticks (timestamp, precio, cantidad, lado del agresor) se convierten a velas OHLCV con `n_trades` y **delta** (volumen comprador menos vendedor).
2. **Indicadores por activo:** retorno, SMA20, EMA20, ATR14, VWAP anclado por día y z-score de volumen.
3. **Contexto multi-timeframe:** cada vela de 5 min recibe los indicadores de la última vela de 1h ya cerrada.
4. **Estrategia y backtest:** señal de confluencia (precio vs VWAP + pendiente de la SMA20) con métricas por activo.
5. **Portafolio orientado a eventos:** las señales se convierten en fills que actualizan posiciones, precio promedio y P&L.
6. **Conciliación:** el P&L del portafolio y el del backtest, calculados por caminos independientes, deben coincidir.
7. **Reporte:** resumen por activo, correlación de retornos, estimación de costos y veredicto frente a buy & hold.

---

## Arquitectura

| Módulo | Responsabilidad |
|---|---|
| `data_engine.py` | Generación de ticks, ticks → OHLCV con delta, optimización de dtypes, Parquet y benchmark |
| `modelos.py` | `Instrumento`, `Posicion` y `Portafolio`: contabilidad fill a fill, long y short |
| `analytics.py` | Indicadores multi-activo y contexto multi-timeframe sin lookahead |
| `estrategia.py` | Generación de señales, backtest vectorizado del Mes 1 y backtest realista de la etapa 2 (costos, tamaño según el riesgo, sin ventas en corto) |
| `costos.py` | Comisión y deslizamiento de cada ejecución |
| `riesgo.py` | Tamaño de cada compra, stop y parada por caída máxima |
| `registro.py` | Guarda todos los experimentos en SQLite, salgan bien o mal |
| `estrategias.py` | Las dos estrategias de la etapa 3: tendencia y Fair Value Gap |
| `validacion.py` | Las ocho pruebas que debe aprobar una estrategia |
| `laboratorio.py` | Corre el backtest realista sobre los datos reales de diseño |
| `descarga.py` | Velas reales de Binance: descarga, verificación, calidad y separación del examen final |
| `descarga_ronda2.py` | Velas de todos los pares contra USDT, hasta noviembre de 2025 |
| `monedas.py` | Separa monedas con el mismo nombre y elige las 30 de cada mes |
| `cartera.py` | Motor de una sola cuenta para muchas monedas, con un tope de riesgo total |
| `validacion_ronda2.py` | Las ocho pruebas de la ronda 2 y la comparación con BTC y ETH |
| `correr_ronda2.py` | La única corrida de esas pruebas con los datos reales, hecha el 27 de diciembre de 2026. Ya no corre más |
| `ensayo_ronda2.py` | Las ocho pruebas en 200 mercados inventados donde ninguna regla tiene ventaja, y la prueba 3 sola en otros 1.000 |
| `modelo_ronda3.py` | El modelo de la ronda 3: siete datos de cada señal, lo que aprende cada mes y la nota de 0 a 100 |
| `validacion_ronda3.py` | Si la cuenta mejora cuando la nota decide cuánto se arriesga |
| `correr_ronda3.py` | La única corrida de la ronda 3 con los datos reales. Falta que ChatGPT audite el programa |
| `ensayo_ronda3.py` | Los dos controles que pasa el programa de la ronda 3 antes de usar datos reales |
| `exploracion_ronda3.py` | Cómo se ensayaron las reglas propuestas para la ronda 3, solo con mercados inventados |
| `reporte.py` | Tabla resumen, matriz de correlación y veredicto |
| `tests.py` | 28 tests: casos a mano, invariantes y perturbación |
| `tests_descarga.py` | 15 tests de la descarga, sin usar internet |
| `tests_motor.py` | 52 tests de costos, riesgo, backtest realista y registro |
| `tests_validacion.py` | 23 tests de las estrategias y de las ocho pruebas |
| `tests_ronda2.py` | 123 tests de la ronda 2: descarga, listas, motor y pruebas |
| `tests_ronda3.py` | 51 tests de la ronda 3: los siete datos, el modelo, la decisión, la corrida única y los controles |
| `auditorias/herramientas/` | Programas para comprobar los demás: plantan errores en el código, rehacen los resultados con otras cuentas y cortan la corrida en momentos al azar |
| `main.py` | Orquesta el pipeline completo |

---

## Cómo correrlo

Requiere Python 3.10 o superior.

```bash
pip install numpy pandas pyarrow

python main.py     # pipeline completo: datos, backtest, portafolio, reporte, tests y benchmark
python tests.py    # solo la suite de tests

python descarga.py         # baja las velas reales de BTC y ETH (sin cuenta ni claves)
python tests_descarga.py   # tests de la descarga

python laboratorio.py      # backtest realista con datos reales
python registro.py         # lista de experimentos guardados
python tests_motor.py      # tests de la etapa 2

python validacion.py       # las ocho pruebas de la etapa 3 (tarda varios minutos)
python tests_validacion.py # tests de la etapa 3

python descarga_ronda2.py  # ronda 2: velas de todos los pares contra USDT (puede tardar una hora)
python tests_ronda2.py     # tests de la ronda 2
python tests_ronda3.py     # tests de la ronda 3
```

Con `pip install numba`, que es opcional, el motor de la ronda 2 corre unas 100 veces más rápido.

---

## Resultados

### Benchmark (checkpoint del Mes 1: 1M de ticks → OHLCV en menos de 5 s)

<!-- Reemplazar con la medición de tu máquina: python main.py, paso 7 -->
| Ticks | Tiempo | Velocidad |
|---|---|---|
| ~1.000.000 | 0.494 s | ~2.0M ticks/s |

La meta se cumple con un margen de unas 10 veces. El pipeline usa una sola pasada de `groupby().resample().agg()`; una primera versión con siete pasadas separadas era 3 veces más lenta.

### Tests

**28/28 pasan.** La suite se validó corriéndola contra versiones anteriores del código con bugs conocidos: los detectó todos.

### Backtest (datos sintéticos, velas de 5 min, sin costos)

| | BTC | ETH | SOL |
|---|---|---|---|
| Retorno estrategia | +1.97% | −8.26% | −2.70% |
| Retorno buy & hold | −16.38% | −6.48% | +22.11% |
| Max drawdown estrategia | −11.48% | −25.35% | −19.59% |
| Max drawdown buy & hold | −17.71% | −17.06% | −19.70% |
| Cambios de posición | 29 | 45 | 38 |
| Win rate (velas en mercado) | 50.51% | 48.39% | 45.74% |
| Retorno tras costos aprox. (0.10% por unidad) | −1.13% | −12.76% | −6.80% |

**Conclusión:** la estrategia supera al buy & hold en 1 de 3 activos, y rota demasiado (un cambio cada 6 a 10 velas): los costos estimados la hunden en los tres. Como los datos son un random walk sin tendencia, la ventaja esperada de cualquier estrategia es cero, así que el resultado de BTC se considera ruido. Esto es un resultado válido, no un fracaso: el objetivo del proyecto es que el proceso de evaluación sea correcto.

### Conciliación OOP vs vectorizado

| | P&L portafolio OOP | P&L backtest vectorizado |
|---|---|---|
| BTC | 799.83 | 799.83 |
| ETH | −191.70 | −191.70 |
| SOL | −0.08 | −0.08 |

Dos implementaciones independientes de la misma estrategia (1 unidad por señal) coinciden al centavo.

---

## Decisiones de diseño

- **Sin lookahead, verificado por tests.** Las señales se ejecutan al close que las genera y la posición rinde desde la vela siguiente (`shift(1)` por activo). Los tests alteran los datos del futuro y exigen que nada del pasado cambie.
- **Contexto multi-timeframe sin velas en curso.** Las velas se etiquetan por su inicio (la de 1h "10:00" cierra a las 11:00), así que las columnas superiores se desplazan una vela antes del `merge_asof`.
- **Z-score de volumen con ventana móvil.** Normalizar con la media de toda la historia filtra información futura; lo detectó la suite de tests.
- **Grilla temporal regular.** Las velas sin ticks no se borran: se rellenan con precio plano y volumen cero, porque borrarlas distorsiona ventanas móviles y conteos.
- **Formato long para multi-activo.** Toda operación que mira otras filas se agrupa por activo, y un test que baraja las filas lo garantiza.
- **Precios en `float64`.** `float32` solo tiene unos 7 dígitos significativos, y los errores de redondeo en precios se acumulan en el P&L.
- **Fallar en voz alta.** El portafolio lanza un error si falta el precio de una posición abierta, en vez de retornar un equity incorrecto.

---

## Limitaciones

Las cuatro son del backtest del Mes 1. El backtest realista de la etapa 2 usa datos reales, cobra costos, ejecuta en la apertura de la vela siguiente y calcula el tamaño según el riesgo.

- Datos sintéticos (random walk): sirven para validar la mecánica, no para evaluar estrategias.
- Sin comisiones ni slippage en el backtest; la estimación de costos del reporte es lineal y aproximada.
- Ejecución idealizada al precio de cierre.
- El portafolio opera una unidad fija por señal, sin position sizing.

---

## Próximos pasos

El proyecto dejó de seguir el calendario de estudio y avanza por rondas: más monedas, aprendizaje automático, datos del mercado y noticias. En cada una entra una sola cosa nueva, y se queda solo si mejora al sistema anterior. El detalle está en `docs/PLAN.md`.

- **Ronda 1:** tendencia y FVG en BTC y ETH. Las dos se descartaron (`docs/RESULTADOS_ETAPA3.md`).
- **Ronda 2:** la misma tendencia con el riesgo repartido entre 30 monedas. No mejoró, y se descartó (`docs/RESULTADOS_RONDA2.md`).
- **Ronda 3:** un modelo sencillo califica cada señal y decide cuánto arriesgar. Las reglas están aprobadas (`docs/HIPOTESIS_RONDA3.md`) y el programa está escrito (`docs/DETALLES_RONDA3.md`). Falta la auditoría de ChatGPT, y después se corre una sola vez.
