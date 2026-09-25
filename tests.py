"""
tests.py — Módulo 6: suite de verificación de la plataforma.

Tres familias de tests, de la más simple a la más poderosa:

  1. CASOS A MANO     Input pequeño cuyo resultado calculaste con lápiz.
                      Pregunta: "¿da el número que sé que es correcto?"
  2. INVARIANTES      Reglas que se cumplen SIEMPRE, con cualquier dato.
                      No necesitas saber el resultado, solo la regla
                      (low <= close <= high, los días suman el total...).
  3. PERTURBACIÓN     Cambias el input de forma controlada y verificas qué
                      NO debe cambiar. Así se atrapa el lookahead: si alterar
                      el FUTURO cambia el PASADO, algo mira el futuro.

Regla de oro: si el código tiene un signo, los tests necesitan ambos signos.

Ejecutar:  python tests.py     (runner propio: corre todos y reporta cada uno)
           pytest tests.py     (también compatible)
"""
from __future__ import annotations

import functools
import time

import numpy as np
import pandas as pd

from data_engine import generar_ticks, ticks_a_ohlcv, optimizar_dtypes
from modelos import Posicion, Portafolio, FillInvalidoError
from analytics import agregar_indicadores, contexto_multi_timeframe
from estrategia import generar_senales, backtest

TOL = 1e-9
COLUMNAS_INDICADORES = ['retorno', 'SMA20', 'EMA20', 'ATR14', 'vwap_dia', 'vol_zscore']


# =============================================================================
# DATOS DE PRUEBA (fixtures) — cacheados, los tests los tratan como SOLO LECTURA
# =============================================================================

@functools.lru_cache(maxsize=None)
def _ticks() -> pd.DataFrame:
    """1M de ticks con el tiempo estirado x3 -> ~3 días de datos.

    Se estira para que existan varios días (el VWAP se reinicia por día) y
    suficientes velas de 1h (la SMA20 de 1h necesita 20 horas para existir).
    """
    t = generar_ticks(n_ticks=1_000_000, seed=42)
    inicio = pd.Timestamp('2024-03-01')
    return t.assign(timestamp=inicio + (t['timestamp'] - inicio) * 3)


@functools.lru_cache(maxsize=None)
def _ohlcv_5m() -> pd.DataFrame:
    return ticks_a_ohlcv(_ticks(), '5min')


@functools.lru_cache(maxsize=None)
def _ohlcv_1h() -> pd.DataFrame:
    return ticks_a_ohlcv(_ticks(), '1h')


@functools.lru_cache(maxsize=None)
def _pipeline() -> tuple[pd.DataFrame, pd.DataFrame]:
    return backtest(generar_senales(agregar_indicadores(_ohlcv_5m())))


def _pos(*fills: tuple[float, float]) -> Posicion:
    """Crea una Posicion y le aplica los fills (qty, precio) en orden."""
    p = Posicion()
    for qty, precio in fills:
        p.aplicar_fill(qty, precio)
    return p


def _estado(p: Posicion) -> tuple[float, float, float]:
    return (p.qty, p.precio_promedio, p.pnl_realizado)


# =============================================================================
# FAMILIA 1 — CASOS A MANO
# Cada test long tiene su espejo short: ahí vivía el bug del Módulo 2.
# =============================================================================

def test_promedio_long():
    p = _pos((+2, 100), (+1, 106))
    assert p.qty == 3 and np.isclose(p.precio_promedio, 102), _estado(p)


def test_reducir_long():
    p = _pos((+2, 100), (+1, 106), (-1, 110))   # vendo a 110 algo que costó 102
    assert np.isclose(p.pnl_realizado, 8), _estado(p)
    assert p.qty == 2 and np.isclose(p.precio_promedio, 102), _estado(p)


def test_round_trip_long():
    p = _pos((+1, 100), (-1, 110))
    assert p.qty == 0 and np.isclose(p.pnl_realizado, 10), _estado(p)


def test_flip_desde_long():
    p = _pos((+2, 102), (-3, 98))                # cierro 2 (pierdo 8), abro 1 short
    assert p.qty == -1 and np.isclose(p.precio_promedio, 98), _estado(p)
    assert np.isclose(p.pnl_realizado, -8), _estado(p)


def test_aumentar_short():
    p = _pos((-2, 100), (-1, 106))
    assert p.qty == -3 and np.isclose(p.precio_promedio, 102), _estado(p)


def test_reducir_short():
    p = _pos((-2, 100), (+1, 90))                # vendí a 100, recompro a 90: +10
    assert np.isclose(p.pnl_realizado, 10), f"esperado +10, obtenido {p.pnl_realizado}"
    assert p.qty == -1 and np.isclose(p.precio_promedio, 100), _estado(p)


def test_flip_desde_short():
    p = _pos((-2, 100), (+3, 90))                # cierro 2 short (+20), abro 1 long
    assert p.qty == 1 and np.isclose(p.precio_promedio, 90), _estado(p)
    assert np.isclose(p.pnl_realizado, 20), _estado(p)


def test_no_realizado_short():
    p = _pos((-1, 98))
    assert np.isclose(p.pnl_no_realizado(90), 8), "un short gana cuando el precio cae"


def test_fill_invalido_no_toca_estado():
    p = _pos((+2, 100))
    antes = _estado(p)
    for qty, precio in [(0, 100), (1, 0), (1, -5)]:
        try:
            p.aplicar_fill(qty, precio)
        except FillInvalidoError:
            pass
        else:
            raise AssertionError(f"fill ({qty}, {precio}) debió lanzar FillInvalidoError")
        assert _estado(p) == antes, f"el fill inválido ({qty}, {precio}) alteró el estado"


def test_portafolio_cash_round_trip():
    pf = Portafolio(10_000)
    pf.procesar_fill('BTC', +2, 100)
    pf.procesar_fill('BTC', -2, 110)
    assert np.isclose(pf.cash, 10_020), pf.cash
    assert np.isclose(pf.equity({'BTC': 999}), 10_020), "sin posición, el precio no importa"


def test_equity_precio_extra_se_ignora():
    pf = Portafolio(10_000)
    pf.procesar_fill('BTC', +1, 100)
    assert np.isclose(pf.equity({'BTC': 105, 'ETH': 2300}), 10_005)


def test_equity_precio_faltante_falla():
    pf = Portafolio(10_000)
    pf.procesar_fill('BTC', +1, 100)
    try:
        valor = pf.equity({})
    except KeyError:
        return
    raise AssertionError(f"con BTC abierto y sin su precio debió fallar; retornó {valor}")


def test_ohlcv_caso_a_mano():
    # El ejemplo de la explicación del delta: 5 ticks dentro de la misma vela
    ticks = pd.DataFrame({
        'timestamp': pd.to_datetime(['2024-03-01 10:00:01', '2024-03-01 10:00:20',
                                     '2024-03-01 10:01:05', '2024-03-01 10:02:30',
                                     '2024-03-01 10:04:59']),
        'ticker':    'BTC',
        'price':     [100.0, 101.0, 99.0, 102.0, 100.5],
        'qty':       [0.5, 1.2, 0.3, 2.0, 0.8],
        'is_buyer':  [True, False, True, True, False],
    })
    v = ticks_a_ohlcv(ticks, '5min').iloc[0]
    esperado = {'open': 100.0, 'high': 102.0, 'low': 99.0, 'close': 100.5,
                'volume': 4.8, 'n_trades': 5, 'delta': 0.8}
    for col, valor in esperado.items():
        assert np.isclose(v[col], valor), f"{col}: esperado {valor}, obtenido {v[col]}"


# =============================================================================
# FAMILIA 2 — INVARIANTES
# =============================================================================

def test_invariante_equity_pnl():
    # Con CUALQUIER secuencia de fills: equity - cash_inicial == P&L total.
    # No hace falta calcular nada a mano: solo se exige que la contabilidad cuadre.
    pf = Portafolio(10_000)
    fills = [('BTC', +2, 100), ('BTC', +1, 106), ('BTC', -1, 110), ('BTC', -3, 98),
             ('BTC', -1, 95), ('BTC', +3, 92), ('ETH', -5, 20), ('ETH', +2, 18),
             ('ETH', -1, 21), ('ETH', +10, 19)]
    for symbol, qty, precio in fills:
        pf.procesar_fill(symbol, qty, precio)
    precios = {'BTC': 97, 'ETH': 22}
    pnl = sum(p.pnl_realizado + p.pnl_no_realizado(precios[s]) for s, p in pf.posiciones.items())
    ganancia = pf.equity(precios) - 10_000
    assert np.isclose(ganancia, pnl), f"equity dice {ganancia:.4f}, las posiciones dicen {pnl:.4f}"


def test_ohlcv_consistencia():
    o = _ohlcv_5m()
    assert (o['low'] <= o[['open', 'close']].min(axis=1) + TOL).all(), "low > open/close"
    assert (o['high'] >= o[['open', 'close']].max(axis=1) - TOL).all(), "high < open/close"
    assert (o['volume'] >= 0).all() and (o['n_trades'] >= 0).all()


def test_delta_acotado_por_volumen():
    o = _ohlcv_5m()
    malas = (o['delta'].abs() > o['volume'] + TOL).sum()
    assert malas == 0, f"{malas} velas con |delta| > volume (error de signo o agregación)"


def test_reglas_agregacion():
    # La vela de 1h armada desde TICKS debe ser idéntica a agregar sus 12 velas de 5min.
    # (La spec decía semanal vs diario; con ~3 días de datos se prueba 1h vs 5min:
    #  es la misma regla OHLCV.)
    reglas = {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last',
              'volume': 'sum', 'n_trades': 'sum', 'delta': 'sum'}
    desde_5m = _ohlcv_5m().groupby('ticker').resample('1h').agg(reglas)
    desde_5m = desde_5m.reset_index(level='ticker')
    a = _ohlcv_1h().set_index('ticker', append=True).sort_index()
    b = desde_5m.set_index('ticker', append=True).sort_index()
    assert len(a) == len(b), f"1h tiene {len(a)} velas, 5m agregado {len(b)}"
    for col in reglas:
        assert np.allclose(a[col], b[col]), f"columna '{col}' no coincide"


def test_vwap_se_ancla_cada_dia():
    df = agregar_indicadores(_ohlcv_5m())
    assert df.index.normalize().nunique() >= 2, "los datos no cruzan días: el test no probaría nada"
    clave = df['ticker'].astype(str) + df.index.strftime('%Y-%m-%d')
    primera = ~clave.duplicated().to_numpy()          # primera vela de cada (ticker, día)
    tipico = (df['high'] + df['low'] + df['close']) / 3
    assert np.allclose(df.loc[primera, 'vwap_dia'], tipico[primera]), \
        "en la primera vela del día el VWAP debe ser su precio típico (reinicio del ancla)"


def test_columnas_metricas():
    # Contrato de salida: los Módulos 5 y 6 leen estas columnas POR NOMBRE.
    _, met = _pipeline()
    esperadas = {'retorno_total_pct', 'retorno_buyhold_pct', 'max_drawdown_pct',
                 'max_drawdown_bh_pct', 'dias_long', 'dias_short', 'dias_fuera',
                 'num_cambios_senal', 'win_rate_dias_pct'}
    faltan, sobran = esperadas - set(met.columns), set(met.columns) - esperadas
    assert not faltan and not sobran, f"faltan={faltan} sobran={sobran}"


def test_equity_buyhold():
    df, met = _pipeline()
    g = df.groupby('ticker')['close']
    esperado = (g.last() / g.first() - 1) * 100
    assert np.allclose(met['retorno_buyhold_pct'], esperado.reindex(met.index))


def test_dias_suman():
    df, met = _pipeline()
    total = met['dias_long'] + met['dias_short'] + met['dias_fuera']
    assert (total == df.groupby('ticker').size().reindex(met.index)).all(), total


def test_escala_pct():
    df, met = _pipeline()
    # "Estar entre 0 y 100" NO basta: 0.47 también lo está. Por eso cada métrica
    # se recalcula de forma independiente y se compara.
    pos = df['senal_ejecutable']
    dentro = pos.isin([1, -1])
    fraccion = (df['retorno_estrategia'] > 0)[dentro].groupby(df['ticker'][dentro]).mean()
    assert np.allclose(met['win_rate_dias_pct'], fraccion.reindex(met.index) * 100), \
        "win_rate_dias_pct no está en escala 0-100"

    close = df.groupby('ticker')['close']
    dd_bh = (df['close'] / close.cummax() - 1).groupby(df['ticker']).min() * 100
    assert np.allclose(met['max_drawdown_bh_pct'], dd_bh.reindex(met.index)), \
        "max_drawdown_bh_pct no está en escala 0-100"
    for col in ['max_drawdown_pct', 'max_drawdown_bh_pct']:
        assert met[col].between(-100, 0).all(), f"{col} fuera de [-100, 0]"


def test_optimizar_preserva_precios():
    o = _ohlcv_5m()
    precios = ['open', 'high', 'low', 'close']
    opt = optimizar_dtypes(o, precios=precios)
    for col in precios:
        assert opt[col].dtype == 'float64', f"{col} fue downcasteado a {opt[col].dtype}"
        assert (opt[col] == o[col]).all(), f"{col} cambió de valor"


def test_no_mutacion():
    ind5 = agregar_indicadores(_ohlcv_5m())
    ind1 = agregar_indicadores(_ohlcv_1h())
    casos = [
        ('ticks_a_ohlcv',            ticks_a_ohlcv,            (_ticks(),)),
        ('optimizar_dtypes',         optimizar_dtypes,         (_ohlcv_5m(),)),
        ('agregar_indicadores',      agregar_indicadores,      (_ohlcv_5m(),)),
        ('generar_senales',          generar_senales,          (ind5,)),
        ('backtest',                 backtest,                 (generar_senales(ind5),)),
        ('contexto_multi_timeframe', contexto_multi_timeframe, (ind5, ind1, ['EMA20'])),
    ]
    for nombre, funcion, args in casos:
        # Se pasan COPIAS: si la función muta, no contamina los datos cacheados
        entradas = [a.copy() if isinstance(a, pd.DataFrame) else a for a in args]
        fotos = [a.copy() if isinstance(a, pd.DataFrame) else a for a in entradas]
        funcion(*entradas)
        for entrada, foto in zip(entradas, fotos):
            if isinstance(entrada, pd.DataFrame):
                assert entrada.equals(foto), f"{nombre} modificó su argumento"


# =============================================================================
# FAMILIA 3 — PERTURBACIÓN (anti-lookahead y orden de filas)
# =============================================================================

def _corte(ohlcv: pd.DataFrame, velas_desde_el_final: int = 50) -> pd.Timestamp:
    tiempos = np.sort(ohlcv.index.unique())
    return pd.Timestamp(tiempos[-velas_desde_el_final])


def _alterar_futuro(ohlcv: pd.DataFrame, t_corte: pd.Timestamp) -> pd.DataFrame:
    """Copia con precios x1.5 y volumen x3 en toda vela >= t_corte."""
    df = ohlcv.copy()
    futuro = df.index >= t_corte
    for col in ['open', 'high', 'low', 'close']:
        df.loc[futuro, col] = df.loc[futuro, col] * 1.5
    df.loc[futuro, 'volume'] = df.loc[futuro, 'volume'] * 3
    return df


def _columnas_que_cambian(a: pd.DataFrame, b: pd.DataFrame,
                          t_corte: pd.Timestamp, columnas: list[str]) -> list[str]:
    """Columnas cuyo valor difiere entre a y b en filas ANTERIORES a t_corte."""
    ka = a[a.index < t_corte].set_index('ticker', append=True).sort_index()
    kb = b[b.index < t_corte].set_index('ticker', append=True).sort_index()
    return [c for c in columnas
            if not np.allclose(ka[c].astype(float), kb[c].astype(float), equal_nan=True)]


def test_senales_sin_lookahead():
    o = _ohlcv_5m()
    t = _corte(o)
    base = generar_senales(agregar_indicadores(o))
    alt = generar_senales(agregar_indicadores(_alterar_futuro(o, t)))
    # Control: la perturbación debe cambiar ALGO después del corte; si no,
    # el test pasaría sin haber probado nada.
    assert not np.allclose(base.loc[base.index >= t, 'close'], alt.loc[alt.index >= t, 'close'])
    cambian = _columnas_que_cambian(base, alt, t, ['senal'])
    assert not cambian, "alterar el FUTURO cambió señales del PASADO"


def test_indicadores_sin_lookahead():
    o = _ohlcv_5m()
    t = _corte(o)
    base = agregar_indicadores(o)
    alt = agregar_indicadores(_alterar_futuro(o, t))
    cambian = _columnas_que_cambian(base, alt, t, COLUMNAS_INDICADORES)
    assert not cambian, f"indicadores que usan información del futuro: {cambian}"


def test_mtf_sin_lookahead():
    # Corte a MITAD de una hora: la vela de 1h en curso contiene ticks de antes
    # y de después del corte — exactamente el caso que el merge naive falla.
    t = pd.Timestamp(np.sort(_ohlcv_1h().index.unique())[-10]) + pd.Timedelta('30min')
    ticks_alt = _ticks().copy()
    futuro = ticks_alt['timestamp'] >= t
    ticks_alt.loc[futuro, 'price'] = ticks_alt.loc[futuro, 'price'] * 1.5

    def _contexto(ticks: pd.DataFrame) -> pd.DataFrame:
        ind5 = agregar_indicadores(ticks_a_ohlcv(ticks, '5min'))
        ind1 = agregar_indicadores(ticks_a_ohlcv(ticks, '1h'))
        return contexto_multi_timeframe(ind5, ind1, ['close', 'EMA20', 'SMA20'])

    base, alt = _contexto(_ticks()), _contexto(ticks_alt)
    nuevas = [c for c in base.columns if c not in agregar_indicadores(_ohlcv_5m()).columns]
    assert nuevas, "contexto_multi_timeframe no agregó columnas"
    assert base.loc[base.index < t, nuevas].notna().any().all(), \
        "las columnas de contexto son todo NaN antes del corte: el test no probaría nada"
    cambian = _columnas_que_cambian(base, alt, t, nuevas)
    assert not cambian, f"el contexto de 1h filtra información futura en: {cambian}"


def test_backtest_invariante_al_orden():
    # Barajar las filas no debe cambiar nada: atrapa CUALQUIER operación que
    # mire "la fila anterior" sin agrupar por ticker (el bug del diff del Módulo 4).
    _, met = _pipeline()
    senales = generar_senales(agregar_indicadores(_ohlcv_5m()))
    _, met_barajado = backtest(senales.sample(frac=1, random_state=0))
    pd.testing.assert_frame_equal(met.sort_index(), met_barajado.sort_index(), check_dtype=False)


# =============================================================================
# RUNNER — corre todos los tests y reporta cada uno (no se detiene en el primero)
# =============================================================================

def _correr_todos() -> int:
    tests = [(n, f) for n, f in globals().items() if n.startswith('test_') and callable(f)]
    fallos = 0
    for nombre, test in tests:
        t0 = time.perf_counter()
        try:
            test()
            print(f"  [OK]    {nombre}  ({time.perf_counter() - t0:.2f}s)")
        except AssertionError as e:          # el test detectó un problema en el código
            fallos += 1
            print(f"  [FALLA] {nombre}\n            -> {e}")
        except Exception as e:               # el test ni siquiera pudo correr
            fallos += 1
            print(f"  [ERROR] {nombre}\n            -> {type(e).__name__}: {e}")
    print(f"\n{len(tests) - fallos}/{len(tests)} tests pasan")
    return fallos


if __name__ == '__main__':
    import sys
    sys.exit(1 if _correr_todos() else 0)