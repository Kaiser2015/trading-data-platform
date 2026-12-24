"""
tests_motor.py — Verificación de la etapa 2: costos, riesgo, motor y registro.

Además de las tres familias de tests.py (casos a mano, invariantes y
perturbación), aquí hay una cuarta:

  4. SEGUNDA VERSIÓN   El mismo motor, escrito de otra forma y de la manera más
                       simple posible (_motor_simple). Se comparan los dos sobre
                       cientos de mercados al azar.

Ejecutar:  python tests_motor.py
"""
from __future__ import annotations

import contextlib
import functools
import importlib.util
import linecache
import math
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

import registro
from costos import Costos
from descarga import DatosInvalidosError, cargar_velas_diseno, completar_grilla
from estrategia import backtest_realista, conciliar_realista, solo_comprado
from riesgo import Riesgo, calcular_compra, debe_detenerse

GRATIS = Costos(0, 0)
SIN_PARADA = Riesgo(caida_maxima=1.0)


# =============================================================================
# FÁBRICA DE MERCADOS
# =============================================================================

def _mercado(velas: list[tuple], ticker: str = 'BTC') -> pd.DataFrame:
    """Velas a mano: (open, high, low, close, senal, ATR14[, n_trades])."""
    filas = [(*v, 5) if len(v) == 6 else v for v in velas]
    idx = pd.date_range('2024-01-01', periods=len(filas), freq='h', name='timestamp')
    df = pd.DataFrame(filas, columns=['open', 'high', 'low', 'close', 'senal', 'ATR14', 'n_trades'], index=idx)
    df.insert(0, 'ticker', ticker)
    return df


def _azar(semilla: int, n: int = 400, ticker: str = 'BTC') -> pd.DataFrame:
    """Mercado al azar con saltos entre velas, horas sin operaciones y ATR que falta al inicio."""
    g = np.random.default_rng(semilla)
    cierre = 100 * np.exp(np.cumsum(g.normal(0, 0.02, n)))
    apertura = np.r_[100, cierre[:-1]] * np.exp(g.normal(0, 0.006, n))
    alto = np.maximum(apertura, cierre) * (1 + g.exponential(0.006, n))
    bajo = np.minimum(apertura, cierre) * (1 - g.exponential(0.006, n))
    vacia = g.random(n) < 0.04
    vacia[0] = False
    for i in np.flatnonzero(vacia):
        apertura[i] = alto[i] = bajo[i] = cierre[i] = cierre[i - 1]
    atr = pd.Series(alto - bajo).rolling(14).mean() * g.choice([0.3, 1, 2])
    senal = (np.repeat(g.random(n // 8 + 1), 8)[:n] > 0.45).astype(int)
    return pd.DataFrame({'ticker': ticker, 'open': apertura, 'high': alto, 'low': bajo, 'close': cierre,
                         'senal': senal, 'ATR14': atr.to_numpy(), 'n_trades': np.where(vacia, 0, 7)},
                        index=pd.date_range('2024-01-01', periods=n, freq='h', name='timestamp'))


def _debe_fallar(error: type[Exception], funcion, *args, **kwargs) -> None:
    try:
        funcion(*args, **kwargs)
    except error:
        return
    raise AssertionError(f"debía lanzar {error.__name__} y no lo hizo")


# =============================================================================
# 1. COSTOS Y RIESGO
# =============================================================================

def test_costos_a_mano():
    c = Costos(comision=0.001, deslizamiento=0.0005)
    assert math.isclose(c.precio_compra(100), 100.05)
    assert math.isclose(c.precio_venta(100), 99.95)
    assert math.isclose(c.cobrar(2, 100.05), 0.2001) and math.isclose(c.cobrar(-2, 100.05), 0.2001)
    assert math.isclose(c.por(1.5).comision, 0.0015) and math.isclose(c.por(1.5).deslizamiento, 0.00075)
    _debe_fallar(ValueError, Costos, -0.001, 0)


def test_compra_a_mano():
    # Sin costos: precio 100, ATR 2 -> stop 96, se arriesgan 4 por unidad.
    # 1 % de 10.000 = 100 -> 25 unidades
    qty, stop = calcular_compra(10_000, 10_000, 100, 2, GRATIS, Riesgo())
    assert (qty, stop) == (25, 96)


def test_perdida_planeada_incluye_costos():
    # Con costos: comprar y salir justo en el stop pierde exactamente el 1 %
    c = Costos()
    qty, stop = calcular_compra(10_000, 10_000, 100, 2, c, Riesgo())
    pagado = qty * c.precio_compra(100) + c.cobrar(qty, c.precio_compra(100))
    recibido = qty * c.precio_venta(stop) - c.cobrar(qty, c.precio_venta(stop))
    assert math.isclose(pagado - recibido, 100)


def test_nunca_gasta_mas_que_el_efectivo():
    # ATR pequeño: el riesgo pediría ~286 unidades, pero solo alcanza para ~99,85
    c = Costos()
    qty, _ = calcular_compra(10_000, 10_000, 100, 0.05, c, Riesgo())
    assert math.isclose(qty * c.precio_compra(100) * (1 + c.comision), 10_000)


def test_no_compra_sin_datos_validos():
    for atr in [math.nan, 0, -1, math.inf, 60]:      # con 60, el stop quedaría en -20
        assert calcular_compra(10_000, 10_000, 100, atr, GRATIS, Riesgo())[0] == 0, atr
    assert calcular_compra(10_000, 0, 100, 2, GRATIS, Riesgo())[0] == 0


def test_limite_de_caida():
    assert not debe_detenerse(8_501, 10_000, Riesgo())
    assert debe_detenerse(8_500, 10_000, Riesgo())


# =============================================================================
# 2. MOTOR: CASOS A MANO
# =============================================================================

def test_operacion_completa_a_mano():
    # La señal aparece al cierre de la vela 0 -> compra en la apertura de la 1 (100).
    # Desaparece al cierre de la 2 -> vende en la apertura de la 3 (110).
    # 25 unidades * 10 = 250 de ganancia sin costos.
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 106, 99, 105, 1, 2),
                  (105, 109, 104, 108, 0, 2), (110, 112, 109, 111, 0, 2)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo())
    assert r.ejecuciones['precio'].tolist() == [100, 110]
    assert r.ejecuciones['cantidad'].tolist() == [25, -25]
    assert r.metricas.loc['BTC', 'capital_final'] == 10_250
    assert r.operaciones['ganancia'].tolist() == [250]


def test_comisiones_se_cobran_dos_veces():
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 106, 99, 105, 0, 2), (100, 101, 99, 100, 0, 2)])
    r = backtest_realista(m, 10_000, Costos(0.001, 0), Riesgo())
    qty = r.ejecuciones['cantidad'].iloc[0]
    assert math.isclose(r.metricas.loc['BTC', 'capital_final'], 10_000 - 2 * qty * 100 * 0.001)


def test_stop_en_la_misma_vela_de_la_compra():
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 95, 97, 1, 2)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo())
    assert r.ejecuciones['motivo'].tolist() == ['señal', 'stop']
    assert r.metricas.loc['BTC', 'capital_final'] == 9_900          # exactamente 1 % menos


def test_tocar_el_stop_exacto_vende():
    for minimo, vende in [(96.0, True), (96.01, False)]:      # el stop está en 96
        m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, minimo, 100, 1, 2)])
        r = backtest_realista(m, 10_000, GRATIS, Riesgo())
        assert ('stop' in r.ejecuciones['motivo'].tolist()) is vende, minimo


def test_stop_con_decimales_no_se_escapa():
    # Hallazgo H04 de ChatGPT: 100.05 - 2 * 0.06 se guarda como 99.92999999999999,
    # y un mínimo de 99.93 pasaba de largo. La vela siguiente abre en 90.
    m = _mercado([(100, 100.1, 99.9, 100, 1, 0.06), (100, 100.1, 99.93, 100, 1, 0.06), (90, 90, 90, 90, 1, 0.06)])
    r = backtest_realista(m, 1_000, Costos(), Riesgo())
    assert r.ejecuciones.index[-1] == m.index[1] and r.ejecuciones['motivo'].iloc[-1] == 'stop'
    assert math.isclose(r.metricas.loc['BTC', 'capital_final'], 996.3065916, rel_tol=1e-9)


def test_parada_con_decimales_no_se_escapa():
    # Hallazgo H06: el capital quedaba en 85.00000000000001 y la parada no se activaba
    m = _mercado([(6, 6, 6, 6, 1, 0.5), (6, 6, 4, 6, 0, 0.5), (6, 6, 6, 6, 1, 0.5), (6, 6, 6, 6, 1, 0.5)])
    r = backtest_realista(m, 100, Costos(), Riesgo(por_operacion=0.15))
    assert r.metricas.loc['BTC', 'detenido_el'] == str(m.index[1])
    assert len(r.ejecuciones) == 2, "volvió a comprar después de la parada"


def test_no_compra_si_el_stop_queda_sobre_el_mercado():
    # Hallazgo H05: con un ATR menor que el deslizamiento, el stop quedaba en 100.03
    # con el mercado en 100, y se perdía 11 % más de lo planeado
    m = _mercado([(100, 100, 100, 100, 1, 0.01)] * 3)
    assert backtest_realista(m, 1_000, Costos(), Riesgo(por_operacion=0.001)).ejecuciones.empty


def test_sin_saltos_nunca_se_pierde_mas_de_lo_planeado():
    revisadas = 0
    for semilla in range(60):
        m = _azar(semilla)
        m['ATR14'] *= [1, 0.1, 0.02][semilla % 3]
        r = backtest_realista(m, riesgo=Riesgo(por_operacion=0.01, caida_maxima=1.0))
        por_stop = r.operaciones[r.operaciones['motivo_salida'] == 'stop']
        for op in por_stop.itertuples():
            previo = m.index.get_loc(op.entrada) - 1
            stop = op.precio_entrada - 2 * m['ATR14'].iloc[previo]
            if op.salida != op.entrada and m.loc[op.salida, 'open'] <= stop:
                continue                                    # hubo salto: se permite perder más
            capital = r.curva['capital'].iloc[previo]
            assert -op.ganancia <= capital * 0.01 * (1 + 1e-9), f"semilla {semilla}: perdió {-op.ganancia}"
            revisadas += 1
    assert revisadas > 300, revisadas


def test_stop_al_minimo_a_mano():
    # Hallazgo H07: stop en 96, la vela abre en 100 y su mínimo es 90
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 90, 97, 1, 2)])
    normal = backtest_realista(m, 1_000, GRATIS, Riesgo())
    adverso = backtest_realista(m, 1_000, Costos(0, 0, prob_stop_al_minimo=1), Riesgo())
    assert normal.metricas.loc['BTC', 'capital_final'] == 990
    assert adverso.metricas.loc['BTC', 'capital_final'] == 975


def test_mezcla_al_azar_de_stops():
    m = _azar(3, n=1500)
    mezcla = [backtest_realista(m, costos=Costos(prob_stop_al_minimo=0.5, semilla=k), riesgo=SIN_PARADA) for k in range(4)]
    repetida = backtest_realista(m, costos=Costos(prob_stop_al_minimo=0.5, semilla=0), riesgo=SIN_PARADA)
    assert mezcla[0].ejecuciones.equals(repetida.ejecuciones), "la misma semilla dio otro resultado"
    assert len({r.metricas.loc['BTC', 'capital_final'] for r in mezcla}) == 4
    en_minimo = total = 0
    for r in mezcla:
        for op in r.operaciones[r.operaciones['motivo_salida'] == 'stop'].itertuples():
            vela, previa = m.loc[op.salida], m.index.get_loc(op.entrada) - 1
            stop = op.precio_entrada - 2 * m['ATR14'].iloc[previa]
            precio = op.precio_salida / (1 - 0.0005)
            en_stop = math.isclose(precio, min(vela['open'], stop), rel_tol=1e-9)
            assert en_stop or math.isclose(precio, vela['low'], rel_tol=1e-9)
            en_minimo, total = en_minimo + (not en_stop), total + 1
    assert 0.35 < en_minimo / total < 0.65, f"{en_minimo} de {total}"


def test_siempre_al_minimo_no_es_el_peor_caso():
    # Hallazgo R2-1: una mezcla puede terminar peor que vender siempre al mínimo,
    # porque cambia el tamaño de las compras siguientes y el momento de la parada.
    peores = 0
    for semilla in range(12):
        m = _azar(semilla)
        siempre = backtest_realista(m, costos=Costos(prob_stop_al_minimo=1)).metricas.loc['BTC', 'capital_final']
        mezclas = [backtest_realista(m, costos=Costos(prob_stop_al_minimo=0.5, semilla=k)).metricas.loc['BTC', 'capital_final']
                   for k in range(12)]
        peores += min(mezclas) < siempre - 1e-6
    assert peores > 0


def test_limite_de_caida_diminuto_se_rechaza():
    # Hallazgo R2-5: con 0.0000000001, el margen de redondeo detenía todo sin pérdidas
    _debe_fallar(ValueError, Riesgo, caida_maxima=1e-10)
    m = _mercado([(100, 100, 100, 100, 0, 2)] * 3)
    assert backtest_realista(m, riesgo=Riesgo(caida_maxima=0.001)).metricas.loc['BTC', 'detenido_el'] == ''


def test_rechaza_datos_que_harian_perder_una_salida():
    # Tercera auditoría: sin el activo, groupby descartaba la vela de la caída y una
    # pérdida de 10 aparecía como ganancia de 23
    base = _mercado([(100.0, 100.0, 100.0, 100.0, 1, 2), (100.0, 100.0, 99.0, 100.0, 1, 2),
                     (100.0, 100.0, 90.0, 90.0, 1, 2), (110.0, 110.0, 110.0, 110.0, 1, 2)])
    base['n_trades'] = base['n_trades'].astype(float)
    assert backtest_realista(base, 1_000, Costos(), Riesgo()).metricas.loc['BTC', 'capital_final'] == 990
    for columna, valor in [('ticker', None), ('ticker', math.nan), ('ticker', ' '), ('open', math.nan), ('low', math.nan),
                           ('close', 0.0), ('low', -1.0), ('open', math.inf), ('n_trades', math.nan), ('n_trades', -1.0),
                           ('low', 100.5), ('senal', math.nan)]:
        m = base.copy()
        if columna in ('ticker', 'senal'):
            m[columna] = m[columna].astype(object)
        m.iloc[2, m.columns.get_loc(columna)] = valor
        _debe_fallar(ValueError, backtest_realista, m, 1_000)
    _debe_fallar(ValueError, backtest_realista, base.drop(base.index[2]), 1_000)        # falta una vela
    _debe_fallar(ValueError, backtest_realista, base.iloc[:0], 1_000)
    sin_fecha = base.set_axis(pd.DatetimeIndex([*base.index[:3], pd.NaT], name='timestamp'))
    _debe_fallar(ValueError, backtest_realista, sin_fecha, 1_000)
    _debe_fallar(ValueError, backtest_realista, _mercado([(100, 100, 100, 100, 1, 2)] * 3), 0)


def test_rechaza_velas_duplicadas():
    m = _mercado([(100, 100, 100, 100, 1, 2)] * 3)
    _debe_fallar(ValueError, backtest_realista, pd.concat([m, m.iloc[[1]]]))
    backtest_realista(pd.concat([m, m.assign(ticker='ETH')]))      # otro activo a la misma hora: correcto


def test_comprar_y_mantener_espera_a_que_haya_mercado():
    # Hallazgo H03: la primera vela no tiene operaciones, así que no se pudo comprar a 100
    m = _mercado([(100, 100, 100, 100, 0, 2, 0), (120, 120, 120, 120, 0, 2), (120, 132, 120, 132, 0, 2)])
    assert math.isclose(backtest_realista(m, 1_000, GRATIS).metricas.loc['BTC', 'retorno_buyhold_pct'], 10)


def test_tiempo_comprado_cuenta_las_velas_con_stop():
    # Compra y sale por stop en la misma vela: estuvo expuesto en 1 de 2 velas
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 95, 97, 1, 2)])
    assert backtest_realista(m, 1_000, GRATIS).metricas.loc['BTC', 'tiempo_comprado_pct'] == 50
    # Hallazgo R2-4: salir en la apertura no cuenta esa vela, sea por señal o por stop con salto
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 99, 100, 1, 2), (90, 92, 89, 91, 1, 2), (91, 92, 90, 91, 1, 2)])
    assert backtest_realista(m, 1_000, GRATIS).metricas.loc['BTC', 'tiempo_comprado_pct'] == 25
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 99, 100, 0, 2), (100, 101, 99, 100, 0, 2), (100, 101, 99, 100, 0, 2)])
    assert backtest_realista(m, 1_000, GRATIS).metricas.loc['BTC', 'tiempo_comprado_pct'] == 25
    # B02: si el mínimo es la misma apertura, da igual a cuál de los dos precios se venda
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 99, 100, 1, 2), (90, 92, 90, 91, 1, 2), (91, 92, 90, 91, 1, 2)])
    assert [backtest_realista(m, 1_000, Costos(0, 0, p)).metricas.loc['BTC', 'tiempo_comprado_pct'] for p in (0, 1)] == [25, 25]


def test_salto_por_debajo_del_stop_vende_a_la_apertura():
    # Stop en 96, pero la vela abre en 90: no se puede vender a 96. Pierde 2,5 %, no 1 %
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 101, 99, 100, 1, 2), (90, 92, 89, 91, 1, 2)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo())
    assert r.ejecuciones['precio'].iloc[-1] == 90
    assert r.metricas.loc['BTC', 'capital_final'] == 9_750


def test_tras_un_stop_espera_a_que_la_senal_se_apague():
    stop = (100, 101, 95, 100, 1, 2)
    m = _mercado([(99, 101, 98, 100, 1, 2), stop, (100, 101, 99, 100, 1, 2), (100, 101, 99, 100, 0, 2),
                  (100, 101, 99, 100, 1, 2), (100, 101, 99, 100, 1, 2)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo())
    compras = r.ejecuciones[r.ejecuciones['lado'] == 'compra'].index
    assert compras.tolist() == [m.index[1], m.index[5]]


def test_no_opera_en_horas_sin_mercado():
    vacia = (100, 100, 100, 100, 1, 2, 0)
    m = _mercado([(99, 101, 98, 100, 1, 2), vacia, vacia, (101, 102, 100, 101, 1, 2)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo())
    assert r.ejecuciones.index.tolist() == [m.index[3]] and r.ejecuciones['precio'].iloc[0] == 101


def test_parada_total_vende_y_no_vuelve():
    # Con 100 % de riesgo por operación compra 100 unidades; cae 20 % sin tocar el stop (en 60)
    m = _mercado([(100, 101, 99, 100, 1, 20), (100, 101, 99, 100, 1, 20), (100, 100, 79, 80, 1, 20),
                  (81, 82, 80, 81, 1, 20), (81, 90, 80, 90, 0, 20), (90, 91, 89, 90, 1, 20), (90, 99, 89, 99, 1, 20)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo(por_operacion=1.0))
    assert r.ejecuciones['motivo'].tolist() == ['señal', 'parada']
    assert r.ejecuciones.index[-1] == m.index[3]
    assert r.metricas.loc['BTC', 'detenido_el'] == str(m.index[2])


def test_posicion_abierta_se_valora_sin_venderla():
    m = _mercado([(99, 101, 98, 100, 1, 2), (100, 106, 99, 105, 1, 2)])
    r = backtest_realista(m, 10_000, GRATIS, Riesgo())
    fila = r.metricas.loc['BTC']
    assert fila['posicion_abierta'] and fila['num_operaciones'] == 0 and fila['capital_final'] == 10_125


def test_rechaza_ventas_en_corto():
    m = _mercado([(99, 101, 98, 100, -1, 2), (100, 101, 99, 100, 1, 2)])
    _debe_fallar(ValueError, backtest_realista, m)
    assert solo_comprado(m)['senal'].tolist() == [0, 1]
    assert m['senal'].tolist() == [-1, 1], "modificó el original"


# =============================================================================
# 3. INVARIANTES Y PERTURBACIÓN
# =============================================================================

def test_siempre_comprado_y_gratis_iguala_a_comprar_y_mantener():
    m = _azar(1).assign(senal=1, n_trades=5)
    m['ATR14'] = m['open'] * 1e-9 + 1e-9            # riesgo mínimo por unidad: usa todo el efectivo
    m['low'] = m['open'].iloc[1] * 1.0              # nunca toca el stop
    m[['open', 'high', 'low', 'close']] = m[['open', 'high', 'low', 'close']].clip(lower=m['open'].iloc[1])
    r = backtest_realista(m, 10_000, GRATIS, SIN_PARADA)
    assert math.isclose(r.metricas.loc['BTC', 'capital_final'],
                        10_000 * m['close'].iloc[-1] / m['open'].iloc[1], rel_tol=1e-9)


def test_tres_caminos_coinciden():
    for semilla in range(30):
        m = pd.concat([_azar(semilla), _azar(semilla + 1000, ticker='ETH')])
        c = conciliar_realista(backtest_realista(m))
        assert c['coinciden'].all(), f"semilla {semilla}:\n{c}"


def test_nunca_en_corto_ni_con_deuda():
    for semilla in range(50):
        r = backtest_realista(_azar(semilla), riesgo=Riesgo(por_operacion=0.5))
        assert (r.curva['cantidad'] >= 0).all()
        gastado = (r.ejecuciones['cantidad'] * r.ejecuciones['precio'] + r.ejecuciones['comision']).cumsum()
        assert (10_000 - gastado).min() > -1e-6, f"semilla {semilla}: efectivo negativo"


def test_el_futuro_no_cambia_el_pasado():
    m = _azar(7)
    corte = 250
    futuro = m.copy()
    cols = ['open', 'high', 'low', 'close', 'ATR14']
    futuro.iloc[corte:, [futuro.columns.get_loc(c) for c in cols]] *= 3
    futuro.iloc[corte:, futuro.columns.get_loc('senal')] = 1 - m['senal'].iloc[corte:].to_numpy()
    a, b = backtest_realista(m), backtest_realista(futuro)
    pd.testing.assert_frame_equal(a.curva.iloc[:corte], b.curva.iloc[:corte])
    t = m.index[corte]
    pd.testing.assert_frame_equal(a.ejecuciones[a.ejecuciones.index < t], b.ejecuciones[b.ejecuciones.index < t])
    assert not a.curva['capital'].equals(b.curva['capital']), "la perturbación no tuvo efecto: el test no prueba nada"


def test_los_activos_no_se_mezclan():
    btc, eth = _azar(3), _azar(4, ticker='ETH')
    juntos = backtest_realista(pd.concat([btc, eth]).sample(frac=1, random_state=0)).metricas
    assert juntos.loc['BTC'].equals(backtest_realista(btc).metricas.loc['BTC'])
    assert juntos.loc['ETH'].equals(backtest_realista(eth).metricas.loc['ETH'])


def test_no_modifica_la_entrada():
    m = _azar(5)
    copia = m.copy(deep=True)
    backtest_realista(m)
    pd.testing.assert_frame_equal(m, copia)


# =============================================================================
# 4. SEGUNDA VERSIÓN DEL MOTOR
# =============================================================================

def _motor_simple(m: pd.DataFrame, capital: float, com: float, des: float, rpo: float, k: float, dd: float):
    """Las reglas del motor escritas sin usar costos.py ni riesgo.py. Lenta y directa."""
    velas = m.to_dict('records')
    dinero, monedas, stop, pico = capital, 0.0, None, capital
    estado = 'libre'                        # libre | dentro | castigado
    apagado, hechos, cuenta = False, [], []
    for antes, ahora in zip([None] + velas[:-1], velas):
        if antes is not None:
            if antes['senal'] == 0 and estado == 'castigado':
                estado = 'libre'
            if ahora['n_trades'] > 0:
                if estado == 'dentro' and (apagado or antes['senal'] == 0):
                    p = ahora['open'] * (1 - des)
                    dinero += monedas * p * (1 - com)
                    hechos.append((-monedas, p))
                    monedas, estado = 0.0, 'libre'
                elif estado == 'libre' and antes['senal'] == 1 and not apagado and antes['ATR14'] > 0:
                    p = ahora['open'] * (1 + des)
                    s = p - k * antes['ATR14']
                    if s > 0 and s < ahora['open'] * (1 - 1e-9):
                        perdida = p + p * com - (s * (1 - des) - s * (1 - des) * com)
                        monedas = min(dinero * rpo / perdida, dinero / (p + p * com))
                        dinero -= monedas * p + monedas * p * com
                        hechos.append((monedas, p))
                        stop, estado = s, 'dentro'
                if estado == 'dentro' and ahora['low'] <= stop * (1 + 1e-9):
                    p = (ahora['open'] if ahora['open'] < stop else stop) * (1 - des)
                    dinero += monedas * p * (1 - com)
                    hechos.append((-monedas, p))
                    monedas, estado = 0.0, 'castigado'
        total = dinero + monedas * ahora['close']
        pico = total if total > pico else pico
        if total <= pico * (1 - dd) * (1 + 1e-9):
            apagado = True
        cuenta.append(total)
    return hechos, cuenta


def test_segunda_version_coincide():
    vistos = {'stop': 0, 'señal': 0, 'parada': 0}
    for semilla in range(200):
        m = _azar(semilla)
        if semilla % 4 == 0:
            m['ATR14'] *= 0.01                 # stops pegados al mercado, o por encima de él
        rpo, k, dd = [(0.01, 2.0, 0.15), (0.05, 1.0, 0.10), (0.30, 3.0, 0.25)][semilla % 3]
        r = backtest_realista(m, 10_000, Costos(), Riesgo(rpo, k, dd))
        hechos, cuenta = _motor_simple(m, 10_000, 0.001, 0.0005, rpo, k, dd)
        assert len(hechos) == len(r.ejecuciones), f"semilla {semilla}: distinto número de ejecuciones"
        if hechos:
            assert np.allclose(np.array(hechos), r.ejecuciones[['cantidad', 'precio']].to_numpy(float), rtol=1e-9)
        assert np.allclose(cuenta, r.curva['capital'].to_numpy(), rtol=1e-9), f"semilla {semilla}"
        for motivo in r.ejecuciones['motivo']:
            vistos[motivo] += 1
    assert min(vistos.values()) >= 20, f"los mercados al azar no ejercitan todas las reglas: {vistos}"


# =============================================================================
# 5. GRILLA Y REGISTRO
# =============================================================================

def test_completar_grilla_a_mano():
    m = _mercado([(1, 3, 1, 2, 0, 1), (2, 4, 2, 3, 0, 1), (3, 5, 3, 4, 0, 1), (9, 9, 8, 8, 0, 1)])
    m = m.drop(columns=['senal', 'ATR14']).assign(volume=10.0, delta=1.0).drop(m.index[[1, 2]])
    g = completar_grilla(m)
    assert len(g) == 4
    assert (g.iloc[1:3][['open', 'high', 'low', 'close']] == 2).all().all()
    assert (g.iloc[1:3][['volume', 'delta', 'n_trades']] == 0).all().all()
    assert g['ticker'].tolist() == ['BTC'] * 4 and g['close'].iloc[3] == 8


def test_el_laboratorio_no_acepta_datos_del_examen():
    with tempfile.TemporaryDirectory() as t:
        idx = pd.date_range('2025-11-30 22:00', periods=4, freq='h', name='timestamp')
        pd.DataFrame({'ticker': 'BTC', 'open': 1.0, 'high': 1.0, 'low': 1.0, 'close': 1.0, 'volume': 1.0,
                      'n_trades': 1, 'delta': 0.0}, index=idx).to_parquet(Path(t) / 'velas_1h_diseno.parquet')
        _debe_fallar(DatosInvalidosError, cargar_velas_diseno, Path(t))


def _senal_umbral(df: pd.DataFrame, umbral: float) -> pd.DataFrame:
    return df.assign(senal=(df['close'] > umbral).astype(int))


def _senal_igual(df: pd.DataFrame) -> pd.DataFrame:
    return df


def _senal_con_memoria(df: pd.DataFrame, velas: int) -> pd.DataFrame:
    """Compra si el cierre supera el promedio de las últimas velas. Sin historia suficiente, 0."""
    return df.assign(senal=(df['close'] > df['close'].rolling(velas).mean()).astype(int))


def _senal_apagada(df: pd.DataFrame) -> pd.DataFrame:
    return df.assign(senal=0)


def _probar(ruta: Path, nombre: str = 'prueba', hipotesis: str = 'h', umbral: float = 0.0, costos=Costos()):
    m = _azar(1).assign(volume=1.0)
    return registro.correr_experimento(
        m, nombre, hipotesis, {'umbral': umbral}, _senal_umbral, costos=costos, ruta=ruta)[1]


def test_registro_guarda_todo_y_no_repite():
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'
        assert registro.contar_intentos(ruta) == 0
        assert _probar(ruta) == 1
        assert _probar(ruta) == 1, "repetir el mismo experimento lo contó dos veces"
        assert _probar(ruta, umbral=90.0) == 2
        assert _probar(ruta, costos=Costos().por(1.5)) == 3
        assert len(registro.leer_registro(ruta)) == 3
        assert registro.contar_intentos(ruta) == 2, "cambiar los costos no es una variante nueva"


def test_registro_distingue_todo_lo_que_cambia_el_resultado():
    # Hallazgos H09 y H10: estos cinco experimentos quedaban guardados como uno o dos
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'
        m = _mercado([(100, 101, 99, 100, 1, 2), (100, 101, 99, 100, 0, 2), (110, 111, 109, 110, 0, 2)]).assign(volume=1.0)

        def correr(df, generar=_senal_igual, riesgo=Riesgo()):
            r, n = registro.correr_experimento(df, 'x', 'h', {}, generar, GRATIS, riesgo, 1_000, ruta)
            return r.metricas.loc['BTC', 'capital_final'], n

        assert correr(m) == (1_025, 1)
        assert correr(m.assign(n_trades=[5, 0, 5])) == (1_000, 2)            # cambia la actividad
        assert registro.contar_intentos(ruta) == 1, "otros datos no son otra variante"
        assert correr(m.assign(ATR14=4.0)) == (1_012.5, 3)                   # cambia un indicador
        assert correr(m, generar=_senal_apagada) == (1_000, 4)  # cambia la función de la señal
        assert correr(m, riesgo=Riesgo(por_operacion=0.02)) == (1_050, 5)    # cambia el riesgo
        assert correr(m) == (1_025, 1)
        assert registro.contar_intentos(ruta) == 4


def test_registro_avisa_si_un_experimento_cambia_de_resultado():
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'
        _probar(ruta)
        with contextlib.closing(sqlite3.connect(ruta)) as con, con:
            con.execute("UPDATE experimentos SET metricas = replace(metricas, '\"capital_final\": ', '\"capital_final\": 1')")
        _debe_fallar(RuntimeError, _probar, ruta)


def test_registro_exige_hipotesis():
    with tempfile.TemporaryDirectory() as t:
        _debe_fallar(ValueError, _probar, Path(t) / 'r.db', hipotesis='  ')


def _cargar(carpeta: Path, archivo: str, cuerpo: str, funcion: str):
    """Escribe un archivo de estrategia en disco y devuelve una de sus funciones."""
    # write_bytes y no write_text: en Windows, write_text cambia los saltos de línea
    (carpeta / f'{archivo}.py').write_bytes(cuerpo.encode('utf-8'))
    spec = importlib.util.spec_from_file_location(archivo, carpeta / f'{archivo}.py')
    modulo = importlib.util.module_from_spec(spec)
    linecache.clearcache()
    spec.loader.exec_module(modulo)
    return getattr(modulo, funcion)


def _escribir_estrategia(carpeta: Path, cuerpo: str, ayuda: str = 'NIVEL = 100\n'):
    """Un archivo de estrategia con otro de ayuda al lado. Devuelve su función `generar`."""
    (carpeta / 'ayuda_prueba.py').write_bytes(ayuda.encode('utf-8'))
    return _cargar(carpeta, 'estrategia_prueba', cuerpo, 'generar')


def test_registro_cuenta_estrategias_distintas_en_datos_distintos():
    # Hallazgo R2-2: dos funciones distintas con el mismo nombre, probadas en
    # períodos distintos, contaban como una sola variante
    uno = 'def generar(df):\n    return df\n'
    otro = 'def generar(df):\n    return df.assign(senal=1 - df["senal"])\n'
    with tempfile.TemporaryDirectory() as t:
        carpeta, ruta = Path(t).resolve(), Path(t) / 'r.db'
        a, b, c = (_azar(k).assign(volume=1.0) for k in (1, 2, 3))
        registro.correr_experimento(a, 'x', 'h', {}, _escribir_estrategia(carpeta, uno), ruta=ruta)
        registro.correr_experimento(b, 'x', 'h', {}, _escribir_estrategia(carpeta, uno), ruta=ruta)
        assert registro.contar_intentos(ruta) == 1, "otro período no es otra variante"
        registro.correr_experimento(c, 'x', 'h', {}, _escribir_estrategia(carpeta, otro), ruta=ruta)
        assert registro.contar_intentos(ruta) == 2


def test_conteo_de_dos_reglas_en_uno_o_dos_archivos():
    # Condición de cierre de la tercera auditoría: A y B, dos días, conteo 1, 2, 2, 2
    regla = 'def {}(df, umbral):\n    return df.assign(senal=(df["close"] {} umbral).astype(int))\n'
    a, b = regla.format('regla_a', '>='), regla.format('regla_b', '<')
    dias = [_mercado([(100, 100, 100, 100, 0, 2), (100, 100, 100, 100, 0, 2), (110, 110, 110, 110, 0, 2)]).assign(volume=1.0)
            for _ in range(2)]
    dias[1].index = dias[1].index + pd.Timedelta(days=1)
    for juntas in (True, False):
        with tempfile.TemporaryDirectory() as t:
            carpeta, ruta, conteo = Path(t).resolve(), Path(t) / 'r.db', []
            f = {n: _cargar(carpeta, 'reglas' if juntas else f'archivo_{n}', a + b if juntas else cuerpo, f'regla_{n}')
                 for n, cuerpo in (('a', a), ('b', b))}
            for dia, n in [(0, 'a'), (1, 'b'), (0, 'b'), (1, 'a')]:
                registro.correr_experimento(dias[dia], 'x', 'h', {'umbral': 100}, f[n], ruta=ruta)
                conteo.append(registro.contar_intentos(ruta))
            assert conteo == [1, 2, 2, 2], f"juntas={juntas}: {conteo}"


def test_numeros_iguales_no_son_variantes_distintas():
    # Hallazgo B01: multiplo_atr=2 y multiplo_atr=2.0 contaban como dos variantes
    m = _azar(1).assign(volume=1.0)
    with tempfile.TemporaryDirectory() as t:
        ruta, numeros = Path(t) / 'r.db', []
        for multiplo, umbral in [(2, 100), (2.0, 100.0), (np.float64(2), np.int64(100)), (2.5, 100)]:
            numeros.append(registro.correr_experimento(m, 'x', 'h', {'umbral': umbral}, _senal_umbral,
                                                       riesgo=Riesgo(multiplo_atr=multiplo), ruta=ruta)[1])
        assert numeros == [1, 1, 1, 2] and registro.contar_intentos(ruta) == 2


def test_cambiar_los_indicadores_cambia_la_version_de_la_senal():
    antes, carpeta = registro.version_senal(_senal_igual), Path(registro.__file__).parent
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / 'analytics.py').write_bytes((carpeta / 'analytics.py').read_bytes() + b'\n# otro\n')
        original, registro.__file__ = registro.__file__, str(Path(t) / 'registro.py')
        try:
            generar = _cargar(Path(t).resolve(), 'sola', 'def generar(df):\n    return df\n', 'generar')
            con_cambio = registro.version_senal(generar)
            (Path(t) / 'analytics.py').write_bytes((carpeta / 'analytics.py').read_bytes())
            assert registro.version_senal(generar) != con_cambio
        finally:
            registro.__file__ = original
    assert registro.version_senal(_senal_igual) == antes


def test_desde_da_historia_sin_heredar_la_cuenta():
    # Tarea 14: el segundo tramo empieza con cuenta nueva, pero su señal conoce las velas anteriores
    m = _azar(1).assign(volume=1.0)
    corte = m.index[200]
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'
        completo, _ = registro.correr_experimento(m, 'x', 'h', {'velas': 60}, _senal_con_memoria, ruta=ruta)
        tramo, numero = registro.correr_experimento(m, 'x', 'h', {'velas': 60}, _senal_con_memoria, ruta=ruta, desde=corte)
        assert numero == 2 and registro.contar_intentos(ruta) == 1, "otro tramo no es otra variante"
    assert tramo.curva.index[0] == corte and tramo.curva['capital'].iloc[0] == 10_000
    esperado = _senal_con_memoria(m, 60)
    esperado = backtest_realista(esperado[esperado.index >= corte])
    pd.testing.assert_frame_equal(tramo.ejecuciones, esperado.ejecuciones)
    sin_historia = backtest_realista(_senal_con_memoria(m[m.index >= corte], 60))
    assert not sin_historia.ejecuciones.equals(tramo.ejecuciones), "la historia no cambia nada: el test no prueba nada"


def test_editar_el_codigo_sin_cambiar_la_senal_no_suma():
    a, b, c = (_azar(s).assign(volume=1.0) for s in (1, 2, 3))
    alta, tope = 'df["close"] > 100', '(df["close"] > 100) & (df["close"] < 106)'

    def contar(*corridas) -> int:
        """Variantes que quedan en un registro nuevo tras correr cada (velas, condición, comentario)."""
        with tempfile.TemporaryDirectory() as t:
            carpeta, ruta = Path(t).resolve(), Path(t) / 'r.db'
            for velas, condicion, comentario in corridas:
                cuerpo = f'# {comentario}\ndef generar(df):\n    return df.assign(senal=({condicion}).astype(int))\n'
                registro.correr_experimento(velas, 'x', 'h', {}, _escribir_estrategia(carpeta, cuerpo), ruta=ruta)
            return registro.contar_intentos(ruta)

    assert contar((a, alta, 'uno'), (a, alta, 'dos')) == 1, "solo cambió un comentario"
    assert contar((a, alta, 'uno'), (b, alta, 'dos')) == 2, "sin velas en común no se sabe: cuenta"
    for i in range(6):      # cambia el orden en que se comparan
        assert contar((a, alta, f'uno {i}'), (b, alta, f'dos {i}'), (a, alta, f'tres {i}'), (b, alta, f'tres {i}')) == 1
    # Iguales en `a` y distintas en `b` y en `c`: son dos variantes, ni una ni tres
    assert contar(*[(velas, regla, '') for velas in (a, b, c) for regla in (alta, tope)]) == 2


def test_las_filas_sin_huella_no_cuentan_dos_veces():
    # Tarea 14, H14-02: el experimento #1 se guardó antes de que existiera la huella de la señal
    m = _azar(1).assign(volume=1.0)
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'
        registro.correr_experimento(m, 'x', 'h', {}, _senal_igual, ruta=ruta)
        with contextlib.closing(sqlite3.connect(ruta)) as con, con:
            con.execute("UPDATE experimentos SET clave = 'vieja', version_codigo = '69683f68c158', "
                        "datos = json_remove(datos, '$.entrada', '$.entrada_redondeada')")
        assert registro.contar_intentos(ruta) == 1
        registro.correr_experimento(m, 'x', 'h', {}, _senal_igual, ruta=ruta)
        assert len(registro.leer_registro(ruta)) == 2 and registro.contar_intentos(ruta) == 1
        registro.correr_experimento(m, 'x', 'h', {}, _senal_apagada, ruta=ruta)
        assert registro.contar_intentos(ruta) == 2, "otra señal, con otro resultado, sí cuenta"


def test_version_de_senal_sigue_los_archivos_importados():
    cuerpo = 'def generar(df):\n    import ayuda_prueba\n    return df\n'
    with tempfile.TemporaryDirectory() as t:
        carpeta = Path(t).resolve()
        v = [registro.version_senal(_escribir_estrategia(carpeta, cuerpo, ayuda))
             for ayuda in ['NIVEL = 100\n', 'NIVEL = 100\r\n', 'NIVEL = 200\n']]
        assert v[0] == v[1] != v[2]


def test_registro_rechaza_funciones_anonimas():
    def interna(df):
        return df

    @functools.wraps(_senal_igual)              # toma prestado un nombre normal
    def disfrazada(df):
        return interna(df)
    for f in [lambda d: d, interna, disfrazada, functools.partial(_senal_umbral, umbral=1)]:
        _debe_fallar(ValueError, registro.version_senal, f)


def test_registro_distingue_diferencias_minimas():
    # Hallazgo R2-3: mínimos que solo difieren en el decimal 9 cambian la hora del
    # stop, pero quedaban como el mismo experimento porque el capital final coincidía
    with tempfile.TemporaryDirectory() as t:
        ruta, horas, numeros = Path(t) / 'r.db', [], []
        limite = 96 * (1 + 1e-9)
        for minimo in [limite + 1e-9, limite - 1e-9]:
            m = _mercado([(100, 101, 99, 100, 1, 2), (100, 101, minimo, 100, 1, 2),
                          (96, 97, 95, 96, 0, 2), (96, 97, 96, 96, 0, 2)]).assign(volume=1.0)
            r, n = registro.correr_experimento(m, 'x', 'h', {}, _senal_igual, GRATIS, ruta=ruta)
            horas.append(r.ejecuciones.index[-1])
            numeros.append(n)
        assert horas[0] != horas[1] and numeros == [1, 2]

        # Un indicador que cambia en el decimal 10 es otro experimento, pero no otra variante
        ruta = Path(t) / 'r2.db'
        m = _mercado([(100, 101, 99, 100, 1, 2.0), (100, 101, 99, 100, 0, 2.0), (100, 101, 99, 100, 0, 2.0)]).assign(volume=1.0)
        numeros = [registro.correr_experimento(m.assign(ATR14=atr), 'x', 'h', {}, _senal_igual, GRATIS, ruta=ruta)[1]
                   for atr in (2.0, 2.0 + 1e-10)]
        assert numeros == [1, 2] and registro.contar_intentos(ruta) == 1


def test_version_del_motor_ignora_saltos_de_linea():
    antes, carpeta = registro.version_motor(), Path(registro.__file__).parent
    with tempfile.TemporaryDirectory() as t:
        for n in registro.CODIGO_MOTOR:
            texto = (carpeta / n).read_bytes().replace(b'\r\n', b'\n')
            (Path(t) / n).write_bytes(texto.replace(b'\n', b'\r\n'))
        original, registro.__file__ = registro.__file__, str(Path(t) / 'registro.py')
        try:
            assert registro.version_motor() == antes
            (Path(t) / 'riesgo.py').write_bytes(b'x = 1')
            assert registro.version_motor() != antes
        finally:
            registro.__file__ = original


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
