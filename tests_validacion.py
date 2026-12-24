"""
tests_validacion.py — Verificación de las dos estrategias y de las ocho pruebas.

Usa solo mercados inventados. Lo más importante aquí:

  - Ninguna estrategia usa el futuro: la señal de cada vela debe ser la misma
    si se le borran todas las velas siguientes.
  - Las pruebas distinguen: una regla que hace trampa las aprueba, y una regla
    al azar no.

Ejecutar:  python tests_validacion.py
"""
from __future__ import annotations

import math
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

import validacion
from analytics import agregar_indicadores
from costos import Costos
from estrategia import backtest_realista
from estrategias import _atr_diario, fvg, tendencia
from riesgo import Riesgo
from validacion import (Hipotesis, barajar_senal, caida_maxima, comprar_y_mantener, cuenta_total, deflated_sharpe,
                        ganancia, ganancia_por_tipo_de_mes, ganancias_por_operacion, limite_inferior, sharpe_diario,
                        variantes_de_sensibilidad)


# =============================================================================
# MERCADOS INVENTADOS
# =============================================================================

def _velas(filas: list[tuple], ticker: str = 'BTC') -> pd.DataFrame:
    """Velas a mano: (high, low, close). ATR14 fijo en 1."""
    idx = pd.date_range('2024-01-01', periods=len(filas), freq='h', name='timestamp')
    df = pd.DataFrame(filas, columns=['high', 'low', 'close'], index=idx, dtype=float)
    return df.assign(ticker=ticker, open=df['close'], ATR14=1.0, volume=10.0, n_trades=5, delta=0.0)


def _mercado(semilla: int, dias: int = 60, ticker: str = 'BTC', inicio: str = '2022-11-15',
             deriva: float = 0.0) -> pd.DataFrame:
    """Mercado al azar de velas de 1 hora, con los indicadores del Mes 1."""
    g, n = np.random.default_rng(semilla), dias * 24
    cierre = 100 * np.exp(np.cumsum(g.normal(deriva, 0.008, n)))
    apertura = np.r_[100, cierre[:-1]]
    df = pd.DataFrame({'ticker': ticker, 'open': apertura,
                       'high': np.maximum(apertura, cierre) * (1 + g.exponential(0.002, n)),
                       'low': np.minimum(apertura, cierre) * (1 - g.exponential(0.002, n)),
                       'close': cierre, 'volume': g.uniform(1, 10, n), 'n_trades': 5, 'delta': 0.0},
                      index=pd.date_range(inicio, periods=n, freq='h', name='timestamp'))
    return agregar_indicadores(df)


def _dos(semilla: int, **k) -> pd.DataFrame:
    return pd.concat([_mercado(semilla, **k), _mercado(semilla + 500, ticker='ETH', **k)])


REGLAS = [(tendencia, {'velas_entrada': 48, 'velas_salida': 24}),
          (fvg, {'tamano_minimo': 0.25, 'vigencia': 24, 'permanencia': 10})]


# =============================================================================
# 1. ESTRATEGIAS
# =============================================================================

def test_tendencia_a_mano():
    # Máximo de 3 velas y mínimo de 2. Se compara el CIERRE con las velas anteriores.
    v = _velas([(10, 8, 9), (11, 9, 10), (12, 10, 11),
                (13, 11, 12),          # cierre 12 = máximo anterior 12: todavía no
                (14, 12, 13.5),        # 13.5 > 13: enciende
                (14, 12, 13),          # mínimo de las 2 anteriores = 11: sigue
                (13, 11.5, 12),        # mínimo = 12, y 12 no es menor: sigue
                (12, 11, 11.4),        # mínimo = 11.5, y 11.4 es menor: apaga
                (12, 11, 11.8)])
    assert tendencia(v, 3, 2)['senal'].tolist() == [0, 0, 0, 0, 1, 1, 1, 0, 0]


def test_fvg_enciende_y_dura_lo_acordado():
    # Hueco entre 10 (máximo de la vela 0) y 12 (mínimo de la vela 2)
    v = _velas([(10, 9, 9.5), (12, 9.5, 12), (14, 12, 13.5),
                (15, 13, 14),          # no toca el borde superior
                (14, 11.5, 12.5),      # toca 12 y cierra sobre 10: enciende
                (14, 12, 13), (14, 12, 13), (14, 12, 13), (14, 12, 13)])
    assert fvg(v, 0.5, 24, 3)['senal'].tolist() == [0, 0, 0, 0, 1, 1, 1, 0, 0]


def test_fvg_anula_el_hueco_roto():
    v = _velas([(10, 9, 9.5), (12, 9.5, 12), (14, 12, 13.5),
                (13, 9, 9.8),          # atraviesa el hueco y cierra debajo de 10: anulado
                (12.5, 9.8, 12), (12.5, 11, 12)])
    assert fvg(v, 0.5, 24, 3)['senal'].sum() == 0


def test_fvg_sale_si_el_precio_rompe_el_borde():
    v = _velas([(10, 9, 9.5), (12, 9.5, 12), (14, 12, 13.5), (14, 11.5, 12.5), (13, 9, 9.9), (12, 9.5, 11)])
    assert fvg(v, 0.5, 24, 10)['senal'].tolist() == [0, 0, 0, 1, 0, 0]


def test_fvg_vence_y_respeta_el_tamano():
    base = [(10, 9, 9.5), (12, 9.5, 12), (14, 12, 13.5)]
    lejos = [(14, 12.2, 13.5)] * 3         # cerca del borde (12) pero sin tocarlo ni abrir otro hueco
    toque = [(15, 11.5, 13)]
    assert fvg(_velas(base + lejos + toque), 0.5, 4, 3)['senal'].iloc[-1] == 1     # vela 4 de 4
    assert fvg(_velas(base + lejos + toque), 0.5, 3, 3)['senal'].iloc[-1] == 0     # ya venció
    assert fvg(_velas(base + toque), 2.0, 24, 3)['senal'].iloc[-1] == 1            # hueco de 2 = 2 ATR
    assert fvg(_velas(base + toque), 2.1, 24, 3)['senal'].iloc[-1] == 0


def test_fvg_usa_el_hueco_mas_reciente():
    # Segundo hueco entre 14 y 16. Tocar 16 enciende; con el primero (10-12) no se encendería
    v = _velas([(10, 9, 9.5), (12, 9.5, 12), (14, 12, 13.5), (16, 13.5, 16), (18, 16, 17), (18, 15.5, 17)])
    assert fvg(v, 0.5, 24, 3)['senal'].tolist() == [0, 0, 0, 0, 0, 1]


def test_atr_diario_a_mano():
    # 16 días con rango de 1, 2, 3… El ATR del día 15 promedia los días 1 a 14 = 7.5
    filas = []
    for d in range(1, 17):
        filas += [(100 + d, 100, 100)] + [(100, 100, 100)] * 23
    atr = _atr_diario(_velas(filas))
    assert np.isnan(atr[:14 * 24]).all()
    assert (atr[14 * 24:15 * 24] == 7.5).all() and (atr[15 * 24:] == 8.5).all()


def test_ninguna_estrategia_usa_el_futuro():
    v = _dos(1)
    for regla, parametros in REGLAS:
        completa = regla(v, **parametros)
        assert completa['senal'].sum() > 50, f"{regla.__name__}: casi no hay señales, el test no prueba nada"
        for corte in np.random.default_rng(0).choice(v.index.unique()[400:], 60, replace=False):
            corta = regla(v[v.index <= corte], **parametros)
            esperado = completa[completa.index <= corte]
            pd.testing.assert_frame_equal(corta, esperado)


def test_estrategias_no_mezclan_activos_ni_modifican_la_entrada():
    v = _dos(2)
    copia = v.copy(deep=True)
    for regla, parametros in REGLAS:
        juntas = regla(v.sample(frac=1, random_state=0), **parametros)
        for t in ['BTC', 'ETH']:
            sola = regla(v[v['ticker'] == t], **parametros)
            pd.testing.assert_frame_equal(juntas[juntas['ticker'] == t], sola)
    pd.testing.assert_frame_equal(v, copia)


# =============================================================================
# 2. HERRAMIENTAS
# =============================================================================

def _duraciones(s: np.ndarray) -> tuple[list[int], list[int]]:
    largos = np.diff(np.r_[0, np.flatnonzero(np.diff(s)) + 1, len(s)])
    encendidos = [int(x) for k, x in enumerate(largos) if (k + s[0]) % 2 == 1]
    return sorted(encendidos), sorted(int(x) for k, x in enumerate(largos) if (k + s[0]) % 2 == 0)


def test_barajar_conserva_numero_y_duracion():
    for regla, parametros in REGLAS:
        s = regla(_dos(3), **parametros)
        distintas = 0
        for semilla in range(5):
            b = barajar_senal(s, semilla)
            for t in ['BTC', 'ETH']:
                x, y = s[s['ticker'] == t], b[b['ticker'] == t]
                valido = np.isfinite(x['ATR14'].to_numpy())
                inicio = int(np.argmax(valido))
                assert (y['senal'].to_numpy()[:inicio] == x['senal'].to_numpy()[:inicio]).all()
                assert _duraciones(y['senal'].to_numpy()[inicio:]) == _duraciones(x['senal'].to_numpy()[inicio:])
                distintas += not (x['senal'].to_numpy() == y['senal'].to_numpy()).all()
                pd.testing.assert_frame_equal(x.drop(columns='senal'), y.drop(columns='senal'))
        assert distintas == 10
    # También si la señal ya está encendida cuando empieza a existir el ATR
    v = _mercado(3).assign(senal=0)
    v.loc[v.index[:40], 'senal'] = 1
    v.loc[v.index[100:130], 'senal'] = 1
    b = barajar_senal(v, 0)['senal'].to_numpy()
    assert b[13] == 1 and _duraciones(b[13:]) == _duraciones(v['senal'].to_numpy()[13:])


def test_deflated_sharpe_ejemplo_publicado():
    # Ejemplo de Bailey y López de Prado (2014): Sharpe anual 2.5, 1250 días de 250 por año,
    # asimetría -3, curtosis 10, 100 intentos con varianza anual 1/2. Publicaron 0.9004.
    assert abs(deflated_sharpe(2.5 / math.sqrt(250), 1250, -3, 10, 0.5 / 250, 100) - 0.9004) < 0.0005


def test_deflated_sharpe_baja_con_mas_intentos():
    valores = [deflated_sharpe(0.06, 2000, 0, 3, 0.0004, n) for n in (1, 5, 20, 100)]
    assert valores == sorted(valores, reverse=True) and valores[0] > 0.99 and valores[-1] < 0.7


def test_limite_inferior():
    g = np.random.default_rng(1)
    assert limite_inferior(g.normal(1, 1, 200)) > 0 > limite_inferior(g.normal(0, 1, 200))
    assert limite_inferior(np.array([5.0])) == -math.inf


def test_caida_y_sharpe_a_mano():
    assert math.isclose(caida_maxima(np.array([100, 120, 90, 130, 117.0])), 0.25)
    capital = pd.Series([101, 102.01, 100.9899], index=pd.date_range('2024-01-01', periods=3, freq='D'))
    s, r = sharpe_diario(capital, 100)
    assert np.allclose(r, [0.01, 0.01, -0.01]) and math.isclose(s, r.mean() / r.std(ddof=1))


def test_ganancias_por_operacion_suman_la_ganancia():
    v = _dos(4)
    r = backtest_realista(fvg(v, **REGLAS[1][1]), riesgo=Riesgo(caida_maxima=1.0))
    pct = ganancias_por_operacion(r)
    assert len(pct) == len(r.operaciones) > 20
    for t, ops in r.operaciones.groupby('ticker'):
        ultima_cerrada = r.curva.loc[(r.curva['ticker'] == t) & (r.curva.index >= ops['salida'].iloc[-1]), 'capital'].iloc[0]
        x = pct[:len(ops)] if t == 'BTC' else pct[-len(ops):]
        assert math.isclose(10_000 * np.prod(1 + x / 100), ultima_cerrada, rel_tol=1e-9)


def test_tipos_de_mes_a_mano_y_suman_el_total():
    # Enero sube 10 %, febrero cae 10 %, marzo sube 2 % (lateral)
    idx = pd.date_range('2024-01-01', '2024-04-01', freq='h', inclusive='left', name='timestamp')
    precio = np.full(len(idx), 99.0)
    precio[-1] = 99.0 * 1.02
    precio[idx.month == 1] = np.linspace(100, 110, (idx.month == 1).sum())
    v = pd.DataFrame({'ticker': 'BTC', 'open': precio, 'high': precio, 'low': precio, 'close': precio,
                      'n_trades': 5, 'ATR14': 20.0, 'senal': 1}, index=idx)
    r = backtest_realista(v, costos=Costos(0, 0))
    g = ganancia_por_tipo_de_mes(r, v)
    assert g['subida'] > 0 > g['caída'] and g['lateral'] > 0
    assert math.isclose(sum(g.values()), ganancia(r), abs_tol=1e-6)


def test_comprar_y_mantener_a_mano():
    v = pd.concat([_velas([(10, 10, 10), (20, 20, 20)]), _velas([(10, 10, 10), (5, 5, 5)], 'ETH')])
    assert comprar_y_mantener(v, Costos(0, 0)).tolist() == [20_000, 25_000]


def test_variantes_de_sensibilidad():
    v = variantes_de_sensibilidad({'velas_entrada': 480, 'velas_salida': 240})
    assert [p for _, p, _ in v[:2]] == [{'velas_entrada': 384, 'velas_salida': 240}, {'velas_entrada': 480, 'velas_salida': 192}]
    assert [r.multiplo_atr for _, _, r in v] == [2, 2, 1.6, 2, 2, 2.4]
    assert [p['vigencia'] for n, p, _ in variantes_de_sensibilidad({'tamano_minimo': 0.5, 'vigencia': 24}) if 'vig' in n] == [19, 29]


# =============================================================================
# 3. LAS PRUEBAS DISTINGUEN UNA REGLA BUENA DE UNA MALA
# =============================================================================

def _tramposa(df: pd.DataFrame, horas: int) -> pd.DataFrame:
    """Hace trampa a propósito: mira si el precio subirá en las próximas horas."""
    futuro = df.groupby('ticker')['close'].shift(-horas) / df['close'] - 1
    return df.assign(senal=(futuro > 0.02).astype(int))


def _moneda(df: pd.DataFrame, semilla: int) -> pd.DataFrame:
    g = np.random.default_rng(semilla)
    return df.assign(senal=np.repeat(g.random(len(df) // 12 + 1) > 0.5, 12)[:len(df)].astype(int))


def _validar(generar, parametros: dict, semilla: int = 8, escondida: bool = False) -> dict:
    """Las ocho pruebas en pequeño. `escondida` corre antes otra idea sin incluirla en la lista."""
    h = Hipotesis('prueba', 'solo para el test', generar, parametros)
    originales = validacion.REPETICIONES, validacion.REMUESTREOS
    validacion.REPETICIONES, validacion.REMUESTREOS = 40, 500
    try:
        with tempfile.TemporaryDirectory() as t:
            ruta, v = Path(t) / 'r.db', _dos(semilla, dias=100)
            sharpes = validacion.sharpes_de_todas_las_variantes(v, {'prueba': h}, ruta=ruta)
            if escondida:
                validacion.correr_experimento(v, 'otra', 'nadie la mencionó', {'semilla': 7}, _moneda, ruta=ruta)
            return validacion.validar(h, v, sharpes, lambda _: None, ruta=ruta)[0]
    finally:
        validacion.REPETICIONES, validacion.REMUESTREOS = originales


def test_una_regla_tramposa_aprueba():
    r = _validar(_tramposa, {'horas': 12})
    falladas = [p['nombre'] + ': ' + p['detalle'] for p in r['pruebas'] if not p['aprobada']]
    assert r['aprobada'], falladas


def test_una_regla_al_azar_no_aprueba():
    for semilla in range(3):
        r = _validar(_moneda, {'semilla': semilla})
        falladas = {p['numero'] for p in r['pruebas'] if not p['aprobada']}
        assert not r['aprobada'] and len(falladas) >= 4, falladas


def test_datos_nuevos_usa_la_historia_anterior():
    # Tarea 14, H14-01: al cortar las velas en 2023, tendencia perdía los días anteriores
    # y empezaba a operar tarde, aunque esa historia ya se conocía.
    p, v = {'velas_entrada': 240, 'velas_salida': 120}, _dos(6, dias=100)
    corte = validacion.CORTE_TRAMOS

    def sharpe(simulado: pd.DataFrame) -> float:
        return sharpe_diario(cuenta_total(backtest_realista(simulado)), 20_000)[0] * math.sqrt(365)
    completa = tendencia(v, **p)
    con_historia, sin_historia = sharpe(completa[completa.index >= corte]), sharpe(tendencia(v[v.index >= corte], **p))
    assert abs(con_historia - sin_historia) > 0.05, "la historia no cambia nada: el test no prueba nada"
    detalle = _validar(tendencia, p, semilla=6)['pruebas'][1]['detalle']
    assert detalle.endswith(f'desde 2023: {con_historia:.2f}'), f'{detalle} | con historia {con_historia:.2f}'


def test_validar_exige_todas_las_variantes():
    # Probar una idea y no incluirla en la lista haría más fácil la prueba 6
    try:
        _validar(_moneda, {'semilla': 50}, escondida=True)
    except RuntimeError as e:
        assert 'HIPOTESIS' in str(e)
    else:
        raise AssertionError("aceptó una validación con una variante escondida")


def test_las_ocho_pruebas_en_orden():
    r = _validar(_moneda, {'semilla': 9})
    assert [p['numero'] for p in r['pruebas']] == list(range(1, 9))
    assert math.isclose(sum(r['por_anio'].values()), r['ganancia'], abs_tol=1e-6)


# =============================================================================
# RUNNER
# =============================================================================

def _correr_todos() -> int:
    tests = [(n, f) for n, f in globals().items() if n.startswith('test_') and callable(f)]
    fallos = 0
    for nombre, test in tests:
        t0 = time.perf_counter()
        try:
            test()
            print(f"  [OK]    {nombre}  ({time.perf_counter() - t0:.2f}s)")
        except AssertionError as e:
            fallos += 1
            print(f"  [FALLA] {nombre}\n            -> {e}")
        except Exception as e:
            fallos += 1
            print(f"  [ERROR] {nombre}\n            -> {type(e).__name__}: {e}")
    print(f"\n{len(tests) - fallos}/{len(tests)} tests pasan")
    return fallos


if __name__ == '__main__':
    sys.exit(1 if _correr_todos() else 0)
