# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Python (3.10+) platform that turns synthetic tick data into OHLCV candles, computes multi-asset indicators without lookahead, runs a vectorized backtest, and reconciles it against an event-driven portfolio. Month-1 final project of a study plan in algorithmic trading. All code, identifiers, docstrings, and output are in **Spanish** — keep new code consistent with that (e.g. `senal`, `posicion`, `generar_*`, `agregar_*`).

## Si empiezas en un chat nuevo

Lee primero `docs/RELEVO.md`: dice dónde vamos, qué sigue y cómo se trabaja.

## Commands

```bash
pip install numpy pandas pyarrow

python main.py      # full pipeline: data, backtest, portfolio, reconciliation, report, tests, benchmark
python tests.py     # custom runner: runs all test_* functions, reports each, exits 1 on any failure
pytest tests.py     # also works (pytest is not a listed dependency)
pytest tests.py::test_mtf_sin_lookahead           # single test via pytest
python -c "import tests; tests.test_reducir_short()"  # single test without pytest
```

There is no build step, linter config, or package structure — flat modules imported by name. Tests use ~1M ticks and are cached via `functools.lru_cache` fixtures (`_ticks`, `_ohlcv_5m`, `_ohlcv_1h`, `_pipeline`); tests must treat these as read-only.

## Architecture

Pipeline (orchestrated in `main.py`):

```
ticks -> OHLCV (5min, 1h) -> indicators -> 1h context -> signals
      -> vectorized backtest -> OOP portfolio (fills) -> reconciliation -> report
```

- `data_engine.py` — `generar_ticks` (seeded random walk for BTC/ETH/SOL; tests depend on seed determinism), `ticks_a_ohlcv` (single `groupby('ticker').resample().agg()` pass, adds `n_trades` and `delta`), dtype optimization, Parquet I/O, benchmark (checkpoint: 1M ticks → OHLCV in < 5 s).
- `analytics.py` — `agregar_indicadores` (retorno, SMA20, EMA20, ATR14, vwap_dia, vol_zscore) and `contexto_multi_timeframe` (merge_asof of higher-TF columns).
- `estrategia.py` — `generar_senales` (VWAP + SMA20 slope confluence → `senal` ∈ {1, -1, 0}) and `backtest` (returns `(df, metricas)`; metric column names are a contract checked by `test_columnas_metricas` and consumed by `reporte.py`).
- `modelos.py` — event-driven `Posicion` / `Portafolio`: fill-by-fill accounting for long/short including flips. Cash convention: `cash -= qty * precio`.
- `reporte.py` — summary table, return correlation, linear cost estimate, verdict. Prints *and* returns a dict.
- `main.py` — also contains the bridge `simular_portafolio` (signal diffs per ticker → fills) and `conciliar`, which requires OOP P&L and vectorized linear P&L to match exactly (`np.isclose`).

### Invariants that the tests enforce (don't break them)

- **Long format everywhere:** DatetimeIndex (candle *start*) + `ticker` column. Any operation that looks at other rows (`shift`, `rolling`, `ewm`, `cumsum`, `diff`, `pct_change`) must be grouped by `ticker`. `test_backtest_invariante_al_orden` shuffles rows to catch violations.
- **No lookahead:** signal at close of t is executed at that close; position earns from t+1 via per-ticker `shift(1)` (`senal_ejecutable`). Perturbation tests alter future data and require past values to be unchanged. Rolling windows only — never full-history normalization (e.g. `vol_zscore` uses a 288-candle window).
- **Multi-timeframe:** because resample labels candles by start, higher-TF columns are `shift(1)`-ed per ticker before `merge_asof(direction='backward')` so only closed candles are used.
- **Regular time grid:** empty candles are kept (flat price = forward-filled close, volume/delta = 0), not dropped.
- **Prices stay `float64`** (`optimizar_dtypes` skips price columns).
- **No mutation of inputs:** functions copy their DataFrame arguments (`test_no_mutacion`).
- **Fail loudly:** `Portafolio.equity` raises `KeyError` on a missing price for an open position; invalid fills raise `FillInvalidoError` without touching state.
- Test style: hand-computed cases come in long/short mirror pairs; `_pct` metrics are on a 0–100 scale.

## Etapa 2 y plan del proyecto

Lo de arriba describe el proyecto final del Mes 1, que se conserva sin cambios. Encima se construye un sistema que opera criptomonedas en modo simulado y avanza por rondas. Antes de trabajar, lee `docs/PLAN.md` (etapas, rondas y reglas), `docs/DECISIONES.md` (qué se decidió y por qué) y `docs/BITACORA.md` (qué se hizo).

```bash
python descarga.py         # baja las velas reales (datos públicos, sin claves)
python laboratorio.py      # backtest realista sobre los datos de diseño
python registro.py         # experimentos guardados
python tests_descarga.py
python tests_motor.py

python tests_ronda2.py     # todo lo de la ronda 2, sin internet ni datos reales
python descarga_ronda2.py  # velas de todos los pares contra USDT, hasta noviembre de 2025
python ensayo_ronda2.py    # las ocho pruebas en 200 mercados inventados (con numba, cerca de una hora)
python ensayo_ronda2.py --prueba3   # la prueba 3 en otros 1.000, con y sin ventaja (con numba, unas dos horas)

python tests_ronda3.py              # todo lo de la ronda 3, con mercados inventados
python exploracion_ronda3.py        # las reglas de la ronda 3 en 2.600 mercados inventados (con numba y dos núcleos, unas cuatro horas)
python ensayo_ronda3.py --igual     # el programa definitivo da lo mismo que exploracion_ronda3.py en 280 mercados (media hora)
```

- `descarga.py`: velas de 1 hora verificadas. `cargar_velas_diseno()` completa las horas que faltan con precio plano y `n_trades = 0`.
- `costos.py` y `riesgo.py`: comisión, deslizamiento, tamaño de cada compra, stop y parada por caída máxima.
- `estrategia.py`: `backtest_realista` es el motor de la etapa 2. A diferencia del `backtest` del Mes 1, ejecuta en la **apertura de la vela siguiente**, solo está comprado o fuera, y cobra costos.
- `registro.py`: `correr_experimento` corre un backtest y lo guarda en `registro.db`.

Ronda 2, una sola cuenta para unas 30 monedas (el detalle está en `docs/DETALLES_RONDA2.md`):

- `monedas.py`: separa las monedas que usaron el mismo nombre (`LUNA`, `LUNA.2`) y elige la lista de cada mes.
- `cartera.py`: el motor. Recibe una tabla con una fila por señal, no una columna `senal`. `_recorrer` solo usa números y arreglos para que numba pueda compilarlo; sin numba da lo mismo, más lento.
- `validacion_ronda2.py`: las ocho pruebas de la ronda 2. `APRUEBA_SI` tiene los límites de las reglas. Solo acepta los ocho archivos de datos que ya se revisaron (`DATOS_REVISADOS`), armados con la misma versión de `descarga_ronda2.py`, `monedas.py` y `riesgo.py`: si uno cambia, hay que volver a correr la descarga, que aprovecha lo ya bajado. También revisa la huella de las velas de la ronda 1 (`RONDA1_REVISADA`).
- `correr_ronda2.py`: la única corrida con los datos reales, que ya se hizo. Guardó el resultado en `registro.db` antes de mostrarlo. El mismo comando solo vuelve a escribir los archivos.

Ronda 3, un modelo que le pone una nota a cada señal (el detalle está en `docs/DETALLES_RONDA3.md`):

- `cartera.py` recibe el riesgo de cada señal en la columna `peso` de la tabla: 1 es lo normal, y con 0 no se compra. Sin esa columna, todo es como en la ronda 2.
- `modelo_ronda3.py`: los siete datos (`siete_datos`), lo que se aprende cada mes y las notas (`calificar`).
- `validacion_ronda3.py`: la primera etapa de las reglas, `validar`. Las ocho pruebas son la segunda, y se programan solo si hacen falta.
- `correr_ronda3.py`: la única corrida con los datos reales. Se niega si los dos controles de `ensayo_ronda3.py` no pasaron con la misma versión del código: cambiar una letra obliga a repetirlos.
- `ensayo_ronda3.py`: los dos controles. El segundo usa los mercados reservados: solo lo corre Claude, con el programa ya subido a GitHub.
- `exploracion_ronda3.py`: el programa con que se ensayaron las reglas. Se escribió antes y aparte, y el definitivo debe dar lo mismo.
- `auditorias/herramientas/`: `errores_plantados.py`, `rehacer_mercado.py` (la primera etapa por otro camino), `rehacer_ronda2.py` (las 14 cuentas de la ronda 2 con el motor de hoy), `ensayo_general.py` (la corrida completa con la descarga real y precios inventados), `cortes_al_azar.py` y `comparar_motores.py` (el motor de hoy contra el de otra versión).

### Quién hace qué

- **Claude** es la única IA que cambia el código.
- **ChatGPT y Codex** auditan. Sus instrucciones están en `AGENTS.md`.
- **Gemini** repite los cálculos desde una descripción escrita, sin ver el código.
- **Kaiser** aprueba y es el único que maneja claves y dinero.

### Reglas de la etapa 2 en adelante

- **Examen final bajo llave:** no abras `datos/velas_1h_examen.parquet` ni los meses de `datos/crudos/` desde diciembre de 2025. Se miran una sola vez, en la tarea 15. De las monedas nuevas no se descarga ningún mes desde diciembre de 2025.
- **Las reglas de cada ronda se aprueban y se suben a GitHub antes de probar nada.** Las de la ronda 2 están en `docs/HIPOTESIS_RONDA2.md`. Las de la ronda 3 están en `docs/HIPOTESIS_RONDA3.md`, aprobadas el 29 de diciembre de 2026. Un archivo de reglas aprobado no se edita: si hace falta aclarar algo, se agrega al final, con su fecha y con la aprobación de Kaiser. Mientras ChatGPT no audite el programa de la ronda 3, nadie calcula sobre `datos/` los siete datos, ni una nota, ni su relación con las ganancias. Las semillas 90.000 a 90.399 están reservadas para el segundo control de ese programa, y nadie las usa para nada más. Para diseñar se usan otros mercados inventados.
- **Si cambia el programa de la ronda 3, aunque sea una letra,** se repiten sus dos controles: `python ensayo_ronda3.py --igual`, y después los mismos 800 mercados reservados, cuando el cambio ya esté en GitHub. La corrida anterior de los reservados no se borra.
- **Todo programa que sostenga una decisión se guarda en el proyecto,** también los que solo comparan opciones. Lo que queda en el espacio de trabajo de un chat se pierde con el chat.
- **Las ocho pruebas de la ronda 2 ya se corrieron,** una sola vez, el 27 de diciembre de 2026 (`docs/RESULTADOS_RONDA2.md`). No se repiten, y a `correr_ronda2.py` no se le agrega una opción para hacerlo. Sobre `datos/ronda2/` no se prueba otra versión de la estrategia sin reglas nuevas, aprobadas y subidas antes. Rehacer las mismas cuentas para revisar el veredicto sí se puede, con una copia de `registro.db`.
- **Nada que se vea antes de estar guardado.** Un programa que da un veredicto primero guarda todo, de una sola vez, y después lo muestra.
- **Toda estrategia se prueba con `correr_experimento` o `correr_experimento_cartera`,** nunca con el motor suelto. La hipótesis se escribe antes de ver el resultado. `registro.db` no se borra ni se edita.
- **Los límites de las ocho pruebas de la etapa 3 no se ajustan** después de ver un resultado.
- **Las comparaciones contra un límite usan `riesgo.alcanza`, `monedas.supera` o `monedas.al_menos`,** no `<=` ni `>` directo: el redondeo puede saltarse un stop o convertir una igualdad en una superación. Si el límite es cero, `supera` necesita la `escala` (ver `gana_mas` y `es_positivo` en `validacion_ronda2.py`).
- **Una división entre cero no se cambia por cero en silencio.** O hay una regla escrita y aprobada para ese caso, o la cifra queda indefinida y el programa se detiene. Antes de decidir se comprueba que todas las cifras necesarias sean números, y que las fechas sean exactamente las del período.
- **Todo archivo que pueda cambiar un veredicto tiene su huella fijada** antes de la corrida, también los de rondas anteriores. La del código es `version_completa`, en `validacion_ronda2.py`.
- **Una vela que se contradice detiene el programa.** No se descarta ni se convierte en una hora sin operaciones, porque podría esconder un stop.
- **Toda decisión simulada usa solo lo que se sabe en esa hora, también la de los rivales con que se compara.** Se prueba cambiando el futuro y comprobando que lo anterior queda igual. La segunda versión que se escribe para las pruebas no debe repetir las suposiciones de la primera, y otra prueba comprueba la regla misma, sin usar ninguna de las dos.
- **Si varias cuentas se calculan juntas, cada una debe dar lo mismo sola.**
- **Los datos de una señal se miden con toda la historia descargada,** desde octubre de 2019, aunque las señales que cuentan sean las de enero de 2020 en adelante. Un control inventado tampoco recibe datos posteriores a su señal, ni nada que diga de qué moneda era.
- **Ayudar no es entrar al sistema.** Que un modelo mejore una cuenta y que esa cuenta gane dinero son dos preguntas, y cada una tiene su condición.
- **Las señales nuevas comparan `close > close` de hace 20 velas** en lugar de la SMA20 contra la anterior: es lo mismo, sin error de redondeo.
- **Todo hallazgo de una auditoría** se reproduce primero, se corrige con una prueba que falle sin la corrección, y se responde en `auditorias/`.
- **Cada entrega** actualiza `docs/BITACORA.md`, y `docs/DECISIONES.md` si se decidió algo.

## Cómo trabajar conmigo
- Responde en español, con palabras sencillas y pocos pasos.
- Avísame cuándo conviene seguir en un chat nuevo, contigo y con ChatGPT.
- Claude escribe y modifica la lógica de señales, backtest y riesgo; yo la apruebo. Si encuentras un problema, explica la causa raíz y cómo detectarlo, no solo la corrección.
- Antes de cambios en varios archivos, propón un plan y espera mi aprobación.
- Nunca toques credenciales ni archivos .env, ni envíes órdenes reales.

## Bugs mecánicos que suelo cometer (revisa siempre)
- Funciones sin return.
- Mutar argumentos sin .copy().
- Métodos que devuelven un objeto nuevo y no se reasignan (astype, dropna, sort_values, fillna).
- Precedencia de & y | sin paréntesis; comparaciones imposibles.
- Métricas _pct sin multiplicar por 100.