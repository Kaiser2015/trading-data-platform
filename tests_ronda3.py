"""
tests_ronda3.py — Verificación de lo que se programa para la ronda 3.

Hay dos programas, escritos aparte: exploracion_ronda3.py, con el que se ensayaron
las reglas, y el definitivo, que son modelo_ronda3.py, validacion_ronda3.py,
correr_ronda3.py y ensayo_ronda3.py. Cuando los dos hacen lo mismo, los mismos
casos hechos a mano los revisan a los dos.

Todo se prueba con mercados inventados: no usa internet ni datos reales, no toca
los mercados reservados ni escribe en registro.db.

Los datos, las notas y las operaciones se comparan con segundas versiones escritas
aparte (_datos_a_mano, notas_a_mano, _sola_a_mano), que siguen solo la sección «Las
cuentas, con detalle» de docs/HIPOTESIS_RONDA3.md. Las cuentas completas, con la de
tests_ronda2.py (_cuenta_simple).

Ejecutar:  python tests_ronda3.py      (con numba, unos cuatro minutos; sin él, unos seis)
"""
from __future__ import annotations

import contextlib
import functools
import io
import json
import math
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import warnings
from collections.abc import Iterator
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

import cartera
import correr_ronda3
import descarga_ronda2
import ensayo_ronda3 as e3
import exploracion_ronda3 as r3
import modelo_ronda3 as m3
import tests_ronda2 as t2
import validacion_ronda2 as v2
import validacion_ronda3 as v3
from analytics import agregar_indicadores
from cartera import CostosCartera, Mercado, RiesgoCartera, backtest_cartera, simular
from descarga import cargar_velas_diseno
from monedas import HORA, Moneda, guardar_monedas, listas_mensuales, resumir_por_dia, separar_monedas
from registro import contar_intentos, leer_registro
from validacion_ronda2 import FIN, INICIO, intervalo_diferencia, sortear_meses

DIA = pd.Timedelta(days=1)
UNO, OTRO = 3, 2                # semillas. En el 3 hay 24 de 30 señales encendidas al empezar 2020
AQUI = Path(__file__).resolve().parent


# =============================================================================
# MERCADOS DE PRUEBA (solo lectura)
# =============================================================================

@functools.lru_cache(maxsize=None)
def _velas(semilla: int) -> dict[str, pd.DataFrame]:
    return r3.inventar(semilla, 0.027, 1.0)[0]


@functools.lru_cache(maxsize=None)
def _caso(semilla: int) -> r3.Caso:
    return r3.preparar(_velas(semilla))


@functools.lru_cache(maxsize=None)
def _historia(semilla: int) -> m3.Historia:
    """Lo mismo que _caso, armado por el programa definitivo."""
    return e3.historia_inventada(_velas(semilla))


def _cambiar_el_futuro(velas: dict[str, pd.DataFrame], corte: pd.Timestamp) -> dict[str, pd.DataFrame]:
    """Las mismas velas hasta `corte`, incluida. Después, otros precios y otros volúmenes."""
    g, salida = np.random.default_rng(1), {}
    for nombre, v in velas.items():
        v, despues = v.copy(), v.index > corte
        factor = np.exp(np.cumsum(g.normal(0, 0.01, despues.sum())))
        v.loc[despues, ['open', 'high', 'low', 'close']] = v.loc[despues, ['open', 'high', 'low', 'close']].mul(factor, axis=0)
        v.loc[despues, 'volumen_usdt'] *= g.lognormal(0, 1)
        salida[nombre] = v
    return salida


def _debe_fallar(f, error: type[BaseException] = ValueError) -> str:
    """Devuelve el mensaje, para comprobar la causa."""
    try:
        with np.errstate(all='ignore'):
            f()
    except error as e:
        return str(e)
    raise AssertionError("debió detenerse")


@contextlib.contextmanager
def _con(modulo, **cambios) -> Iterator[None]:
    """Cambia por un momento lo que hay en un módulo."""
    antes = {nombre: getattr(modulo, nombre) for nombre in cambios}
    try:
        for nombre, x in cambios.items():
            setattr(modulo, nombre, x)
        yield
    finally:
        for nombre, x in antes.items():
            setattr(modulo, nombre, x)


def _propios(c: r3.Caso, **cambio) -> np.ndarray:
    return r3.siete_datos(c, c.senales['moneda'].to_numpy(), c.enciende, **r3.PRINCIPAL | cambio)


# =============================================================================
# LAS SEÑALES Y CÓMO LE FUE A CADA UNA
# =============================================================================

def test_los_dos_programas_ven_el_mismo_mercado():
    c, h = _caso(UNO), _historia(UNO)
    assert h.mercado.huellas == c.m.huellas and np.array_equal(h.puestos, c.puestos) and np.array_equal(h.meses, c.meses)
    assert h.senales[list(c.senales)].equals(c.senales) and np.array_equal(h.encendida, c.encendida) and len(h.senales) > 900
    assert h.empieza == h.mercado.horas.get_loc(pd.Timestamp('2022-01-01')) and np.array_equal(h.nace, c.nace)
    assert h.senales.loc[h.del_examen, 'enciende'].min() >= h.empieza > h.senales.loc[~h.del_examen, 'enciende'].max()
    assert h.volumen.dtype == np.float64 and np.allclose(h.volumen.cumsum(axis=1), c.volumen, rtol=1e-12)


def _sola_a_mano(m: Mercado, k: int, enciende: int, apaga: int) -> tuple[int, int, float]:
    """Hora de compra, hora de venta y resultado de una señal que se opera sola, con los costos normales."""
    des, com = 0.0005 if m.monedas[k] in ('BTC', 'ETH') else 0.0010, 0.0010
    entra = next((i for i in range(enciende + 1, min(apaga + 1, m.muere[k], len(m.horas))) if m.opera[k, i]), None)
    if entra is None:
        return -1, -1, math.nan
    precio = m.abre[k, entra] * (1 + des)
    stop = precio - 2 * m.atr[k, entra - 1]
    if not (m.atr[k, entra - 1] > 0 and 0 < stop < m.abre[k, entra]):
        return -1, -1, math.nan
    for i in range(entra, len(m.horas)):
        if i > entra and i > apaga and m.opera[k, i]:
            sale = m.abre[k, i]
        elif m.opera[k, i] and m.minimo[k, i] <= stop:
            sale = min(m.abre[k, i], stop)
        elif m.muere[k] <= i:
            sale = 0.0
        else:
            continue
        pago, recibo, peor = precio * (1 + com), sale * (1 - des) * (1 - com), stop * (1 - des) * (1 - com)
        return entra, i, (recibo - pago) / (pago - peor)
    return entra, -1, math.nan


def test_cada_senal_como_si_fuera_sola():
    # Lo que se aprende: la ganancia de cada una con costos, entre lo que planeaba arriesgar, aunque se enciendan juntas
    for semilla in (UNO, OTRO):
        c, h = _caso(semilla), _historia(semilla)
        a_mano = [_sola_a_mano(h.mercado, *x) for x in h.senales[['moneda', 'enciende', 'apaga']].itertuples(index=False)]
        compra, venta, resultado = map(np.array, zip(*a_mano))
        assert np.array_equal(h.senales['compra'], compra) and np.array_equal(h.senales['venta'], venta)
        assert np.array_equal(c.venta, venta) and (venta < 0).sum() > 0
        for x in (h.senales['resultado'], c.resultado):
            assert np.allclose(x, resultado, rtol=1e-7, atol=1e-7, equal_nan=True)
    # En mercados pequeños con saltos y monedas que mueren, y con tantas señales a la vez que en una cuenta normal no cabrían
    for semilla in range(40):
        m, s, *_ = t2._azar(semilla)
        s = pd.concat([s[['moneda', 'enciende', 'apaga']]] * 8).sort_values('enciende', kind='stable', ignore_index=True)
        a_mano = np.array([_sola_a_mano(m, *x) for x in s.itertuples(index=False)])
        assert np.allclose(m3.como_si_fueran_solas(m, s), a_mano, rtol=1e-7, atol=1e-7, equal_nan=True), semilla
    # Si la moneda muere con la posición abierta, se pierde todo lo invertido, que es mucho más de lo que se arriesgaba
    c, eth = _caso(UNO), _caso(UNO).m.monedas.index('ETH')
    larga = c.senales[(c.senales['moneda'] == eth) & (c.venta > c.enciende + 200)].iloc[0]
    velas = _velas(UNO) | {'ETH': _velas(UNO)['ETH'][:c.m.horas[larga['enciende'] + 100]]}
    h = e3.historia_inventada(velas)
    k = h.mercado.monedas.index('ETH')
    ultima = h.senales[(h.senales['moneda'] == k) & (h.senales['enciende'] == larga['enciende'])].iloc[0]
    assert ultima['venta'] == h.mercado.muere[k] and ultima['resultado'] < -2
    assert math.isclose(ultima['resultado'], _sola_a_mano(h.mercado, k, larga['enciende'], int(ultima['apaga']))[2], rel_tol=1e-7)


# =============================================================================
# LOS SIETE DATOS
# =============================================================================

def _encendida(v: pd.DataFrame) -> pd.Series:
    """Si la señal queda prendida al cierre de cada vela: el último de los dos cruces fue hacia arriba."""
    sube = v['close'] > v['high'].shift(1).rolling(480).max()
    baja = v['close'] < v['low'].shift(1).rolling(240).min()
    return pd.Series(np.where(sube, 1.0, np.where(baja, 0.0, np.nan)), v.index).ffill() == 1


def _rangos(v: pd.DataFrame) -> dict[pd.Timestamp, float]:
    """Cuánto se movió la moneda cada día, contando desde el cierre del día anterior."""
    rangos, previo = {}, None
    for dia, del_dia in v.groupby(v.index.normalize()):
        alto, bajo = del_dia['high'].max(), del_dia['low'].min()
        rangos[dia] = alto - bajo if previo is None else max(alto - bajo, abs(alto - previo), abs(bajo - previo))
        previo = del_dia['close'].iloc[-1]
    return rangos


def _datos_a_mano(monedas: dict[str, pd.DataFrame], prendidas: dict[str, pd.Series], rangos: dict[pd.Timestamp, float],
                  lista: list[str], operaciones: pd.DataFrame, moneda: str, t: pd.Timestamp, corta: int, larga: int, racha: int,
                  tope: float) -> list[float]:
    """Los siete datos de una señal, desde las velas. `operaciones` son las de la lista, en orden de cierre."""
    def precio(nombre: str, dias: int) -> float:
        return monedas[nombre].at[t - dias * DIA, 'close']

    def impulso(nombre: str, dias: int) -> float:
        dias = min(dias, (t - monedas[nombre].index[0]) // DIA)
        cambios = [math.log(precio(nombre, j) / precio(nombre, j + 1)) for j in range(min(corta, dias))]
        medio = sum(cambios) / len(cambios)
        s = math.sqrt(sum((x - medio) ** 2 for x in cambios) / (len(cambios) - 1))
        return math.log(precio(nombre, 0) / precio(nombre, dias)) / (s * math.sqrt(dias))

    v = monedas[moneda]
    tiene = (t - v.index[0]) // DIA

    def atr(hora: pd.Timestamp) -> float:
        """ATR de los 14 días completos anteriores al día de `hora`."""
        dias = [hora.normalize() - k * DIA for k in range(1, 15)]
        return sum(rangos[d] for d in dias) / 14 if all(d in rangos for d in dias) else math.nan

    relativo = [atr(t - j * DIA) / precio(moneda, j) for j in range(min(larga, tiene))]
    validos = sorted(x for x in relativo if not math.isnan(x))
    mitad = len(validos) // 2
    mediana = validos[mitad] if len(validos) % 2 else (validos[mitad - 1] + validos[mitad]) / 2
    movido = [v['volumen_usdt'][t - (j + 1) * DIA + HORA:t - j * DIA].sum() for j in range(min(corta, tiene - 1) + 1)]
    ultimas = operaciones.loc[operaciones['cierra'] < t, 'resultado'].tail(racha)
    return [impulso(moneda, corta), impulso(moneda, larga), impulso('BTC', corta),
            sum(prendidas[x].get(t, False) for x in lista) / len(lista),
            math.log(relativo[0] / mediana), math.log((movido[0] + 1) / (np.median(movido[1:]) + 1)),
            sum(min(tope, max(-2.0, x)) for x in ultimas) / len(ultimas) if len(ultimas) >= 5 else math.nan]


def test_los_siete_datos_a_mano():
    # La segunda versión parte de las velas publicadas, y la primera, de la grilla. Se miran todas las señales de los
    # tres primeros meses, que es donde faltaba la historia de 2019 (R3R-03), las que se encienden en la misma hora en que
    # se cierra otra operación, y otras al azar
    c, h = _caso(UNO), _historia(UNO)
    monedas = {x.nombre: x.velas for nombre, v in _velas(UNO).items() for x in separar_monedas(nombre, v, FIN)
               if x.nombre in c.m.monedas}
    prendidas, rangos = ({n: f(v) for n, v in monedas.items()} for f in (_encendida, _rangos))
    ops = pd.DataFrame({'cierra': c.m.horas[np.maximum(c.venta, 0)], 'resultado': c.resultado})[c.venta >= 0]
    ops = ops.sort_values('cierra', kind='stable')
    enciende = c.m.horas[c.enciende]
    primeras = np.flatnonzero(enciende < pd.Timestamp('2020-04-01'))
    a_la_vez = np.flatnonzero(np.isin(c.enciende, c.venta))
    otras = np.random.default_rng(0).choice(np.arange(primeras[-1] + 1, len(enciende)), 40, replace=False)
    assert len(primeras) > 20 and len(a_la_vez) > 0
    for numeros in ({}, {'corta': 24, 'racha': 16, 'tope': 4}, {'larga': 108}):
        n = {k: x for k, x in (r3.PRINCIPAL | numeros).items() if k != 'freno'}
        de_los_dos = _propios(c, **numeros), m3.siete_datos(h, replace(m3.PRINCIPAL, **numeros))
        for i in np.r_[primeras, a_la_vez, otras] if not numeros else np.r_[a_la_vez, otras[:12]]:
            lista = [c.m.monedas[k] for k in c.puestos[c.meses[c.enciende[i]]]]
            moneda = c.m.monedas[c.senales['moneda'][i]]
            a_mano = _datos_a_mano(monedas, prendidas, rangos[moneda], lista, ops, moneda, enciende[i], **n)
            for datos in de_los_dos:
                assert np.allclose(datos[i], a_mano, rtol=1e-8, atol=1e-8, equal_nan=True), (i, datos[i], a_mano)


def test_la_historia_empieza_en_2019():
    # R3R-03: una moneda que existe desde octubre de 2019 tiene 90 días de historia en enero de 2020, y las señales que
    # venían prendidas cuentan en la amplitud
    c = _caso(UNO)
    enero = c.enciende < c.m.hora(pd.Timestamp('2020-02-01'))
    assert enero.sum() >= 5 and c.enciende.min() >= c.m.hora(INICIO) and c.m.horas[0] == pd.Timestamp('2019-10-01')
    datos = _propios(c)
    assert np.isfinite(datos[enero][:, :6]).all()
    vieja = c._replace(nace=np.maximum(c.nace, c.m.hora(INICIO)))        # como si todas nacieran el 1 de enero
    viejos = r3.siete_datos(vieja, *(x[~enero][:5] for x in (c.senales['moneda'].to_numpy(), c.enciende)), **r3.PRINCIPAL)
    assert not np.allclose(viejos[:, 1], datos[~enero][:5, 1])
    primera = c.m.hora(INICIO)
    antes = c.m.senales[(480, 240)]
    prendidas = antes[(antes['enciende'] < primera) & (antes['apaga'] > primera) & antes['moneda'].isin(c.puestos[3])]
    assert len(prendidas) > 20 and c.encendida[c.puestos[3], primera].sum() >= len(prendidas)


def test_mercados_inventados():
    # El dato que sí sirve ocupa el lugar del volumen, en su moneda y en su día
    c = _caso(UNO)
    tabla = np.arange(len(c.m.monedas) * len(c.meses) // 24, dtype=float).reshape(len(c.m.monedas), -1)
    datos = _propios(c._replace(visible=tabla))
    assert np.array_equal(datos[:, 5], c.senales['moneda'] * tabla.shape[1] + c.enciende // 24)
    # Si la relación cambia en 2023, lo anterior queda igual
    igual, otra = _velas(UNO)['BTC'], r3.inventar(UNO, 0.027, 1.0, '2023-01-01')[0]['BTC']
    antes = igual.index < pd.Timestamp('2023-01-01')
    assert igual[antes].equals(otra[otra.index < pd.Timestamp('2023-01-01')])
    assert not np.allclose(igual['close'].iloc[antes.sum() + 1:][:500], otra['close'].iloc[antes.sum() + 1:][:500])
    # Las dos cuentas empiezan el 1 de enero de 2022
    assert c.m.horas[c.bordes[r3.primer_mes(c)]] == pd.Timestamp('2022-01-01') and c.bordes[-1] == len(c.m.horas)


def test_mercados_inventados_para_el_definitivo():
    # El mismo reparto: `z` tiene una fila por nombre, y la segunda M31 usa la de M31
    dias, pedidos, uno, dos = len(_historia(UNO).meses) // 24, [], _velas(UNO), _velas(OTRO)
    z = np.arange(74 * dias, dtype=float).reshape(74, -1)

    def inventar(semilla: int, *_) -> tuple:
        pedidos.append(semilla)
        return (uno, z) if semilla < 1_000_000 else (dos, -z)
    with _con(r3, inventar=inventar):
        h, medir = e3.armar_caso('mucho', UNO)
        k, t = (h.senales[x].to_numpy() for x in ('moneda', 'enciende'))
        base = np.array([n.split('.')[0] for n in h.mercado.monedas])
        fila = np.array([('BTC', 'ETH').index(n) if n in ('BTC', 'ETH') else int(n[1:]) for n in base])
        assert any('.' in n for n in h.mercado.monedas) and len(h.mercado.monedas) > len(set(base))
        propios, datos = m3.siete_datos(_historia(UNO)), medir(m3.PRINCIPAL)
        assert np.array_equal(datos[:, 5], fila[k] * dias + t // 24)
        assert np.array_equal(np.delete(datos, 5, axis=1), np.delete(propios, 5, axis=1), equal_nan=True)
        # Con los datos de otro mercado, las señales son las del primero, y los datos, los de la moneda que presta en el otro
        h, medir = e3.armar_caso('otro mercado', UNO)
        otro = _historia(OTRO)
        presta = r3.monedas_en(_caso(UNO), _caso(OTRO), UNO)
        datos, de_alla = medir(m3.PRINCIPAL), m3.siete_datos(otro, m3.PRINCIPAL, presta, t)
        assert h.senales.equals(_historia(UNO).senales) and pedidos == [UNO, UNO, UNO + 1_000_000] and (datos[:, 5] <= 0).all()
        assert np.array_equal(np.delete(datos, 5, axis=1), np.delete(de_alla, 5, axis=1), equal_nan=True)
        assert np.array_equal(e3.armar_caso('mismo puesto', UNO)[1](m3.PRINCIPAL)[:, 0],
                              m3.siete_datos(otro, m3.PRINCIPAL, r3.monedas_en(_caso(UNO), _caso(OTRO)), t)[:, 0])
    with _con(r3, inventar=lambda *_: (uno, None)):                         # sin tendencias no hay ningún dato visible
        assert np.array_equal(e3.armar_caso('sin tendencias', UNO)[1](m3.PRINCIPAL), propios, equal_nan=True)


def test_un_dato_que_falta_o_es_infinito():
    # R3R-08: sin cinco operaciones cerradas la racha falta. Un dato infinito detiene el programa
    c = _caso(UNO)
    datos = _propios(c._replace(venta=np.full_like(c.venta, -1)))
    assert np.isnan(datos[:, 6]).all() and np.isfinite(datos[:, :6]).all()
    primeros = np.sort(c.venta[c.venta >= 0])
    assert np.array_equal(np.isnan(_propios(c)[:, 6]), c.enciende <= primeros[4])
    k, t = c.senales['moneda'].iloc[-1], c.enciende[-1]
    quieta = c.log_cierre.copy()
    quieta[k, t - 31 * 24:t + 1] = quieta[k, t]                          # 31 días al mismo precio: desviación cero
    _debe_fallar(lambda: _propios(c._replace(log_cierre=quieta)))
    # El definitivo, igual. Además dice cuál dato fue y en qué señal, sin ninguna cifra
    h = _historia(UNO)
    datos = m3.siete_datos(replace(h, senales=h.senales.assign(venta=-1)))
    assert np.isnan(datos[:, 6]).all() and np.isfinite(datos[:, :6]).all()
    assert np.array_equal(np.isnan(m3.siete_datos(h)[:, 6]), c.enciende <= primeros[4])
    quieto = replace(h, mercado=replace(h.mercado, cierra=np.exp(quieta)))
    mensaje = _debe_fallar(lambda: m3.siete_datos(quieto))
    assert f'«impulso largo» es infinito en {h.mercado.monedas[k]}, {h.mercado.horas[t]:%Y-%m-%d %H}' in mensaje


# =============================================================================
# EL FUTURO
# =============================================================================

def _corte(c: r3.Caso) -> pd.Timestamp:
    """La hora de la primera señal desde julio de 2023. Así se nota también mirar una sola hora después."""
    return c.m.horas[c.enciende[c.enciende >= c.m.hora(pd.Timestamp('2023-07-01'))][0]]


def _notas(c: r3.Caso, datos: np.ndarray) -> np.ndarray:
    return r3.poner_notas(datos, c.resultado, c.venta, c.enciende, c.bordes, r3.primer_mes(c), **r3.PRINCIPAL)


def test_nada_usa_el_futuro():
    # Cambiar todo lo que pasa después de una hora no cambia ningún dato, ninguna nota ni la cuenta hasta esa hora
    c = _caso(UNO)
    d, hora = r3.preparar(_cambiar_el_futuro(_velas(UNO), _corte(c))), c.m.hora(_corte(c))
    antes_c, antes_d = c.enciende <= hora, d.enciende <= hora
    datos_c, datos_d = _propios(c), _propios(d)
    assert np.array_equal(datos_c[antes_c], datos_d[antes_d], equal_nan=True) and antes_c.sum() > 500
    notas_c, notas_d = _notas(c, datos_c), _notas(d, datos_d)
    assert np.array_equal(notas_c[antes_c], notas_d[antes_d])
    desde = c.bordes[r3.primer_mes(c)]
    curvas = [r3.cuenta(x.m, x.senales, np.where(x.enciende >= desde, 2 * q, 0), desde=desde)[0]
              for x, q in ((c, notas_c), (d, notas_d))]
    assert np.array_equal(curvas[0][:hora + 1 - desde], curvas[1][:hora + 1 - desde]) and curvas[0][-1] != curvas[1][-1]


def test_nada_usa_el_futuro_en_el_definitivo():
    h, hora = _historia(UNO), _caso(UNO).m.hora(_corte(_caso(UNO)))
    d = e3.historia_inventada(_cambiar_el_futuro(_velas(UNO), _corte(_caso(UNO))))
    antes_h, antes_d = ((x.senales['enciende'] <= hora).to_numpy() for x in (h, d))
    ya_paso = h.meses[hora] - h.meses[h.empieza] + 1                    # filas de los meses que ya habían empezado
    assert antes_h.sum() == antes_d.sum() > 500 and ya_paso == 19
    for n in (m3.PRINCIPAL, *m3.variantes_del_modelo().values()):
        (datos_h, nota_h, meses_h), (datos_d, nota_d, meses_d) = ((y, *m3.calificar(x, y, n)) for x in (h, d)
                                                                  for y in [m3.siete_datos(x, n)])
        assert np.array_equal(datos_h[antes_h], datos_d[antes_d], equal_nan=True), n
        assert np.array_equal(nota_h[antes_h], nota_d[antes_d], equal_nan=True), n
        # Lo que se aprendió cada mes tampoco. En la fila del mes del corte sí cambia cuántas señales tuvo ese mes
        sabido = [x for x in meses_h if x not in ('senales', 'sin_algun_dato')]
        assert meses_h[sabido][:ya_paso].equals(meses_d[sabido][:ya_paso]) and not meses_h.equals(meses_d), n
        if n == m3.PRINCIPAL:
            principales = nota_h, nota_d
    # Ni las cuentas, también la de BTC y ETH
    for riesgo, elegir in ((RiesgoCartera(), lambda x: x.senales[x.del_examen].reset_index(drop=True)),
                           (v3.RIESGO_GRANDES_CON_NOTAS, v3.senales_de_btc_y_eth)):
        curvas = []
        for x, nota in zip((h, d), principales):
            examen, s = x.senales[x.del_examen].reset_index(drop=True), elegir(x)
            pesos = m3.peso(v3.notas_de(s, examen, nota[x.del_examen]))
            curvas.append(simular(x.mercado, s.assign(peso=pesos), riesgo=riesgo, desde=x.empieza)[0])
        hasta = hora + 1 - h.empieza
        assert np.array_equal(curvas[0][:hasta], curvas[1][:hasta]) and curvas[0][-1] != curvas[1][-1]


def test_los_datos_de_otro_mercado_tampoco():
    # R3R-02: en el control sin información, cada señal recibe datos medidos en otro mercado a su misma hora, o antes
    c, otro, propios = _caso(UNO), _caso(OTRO), _propios(_caso(UNO))
    cambiado = r3.preparar(_cambiar_el_futuro(_velas(OTRO), _corte(c)))
    antes = c.enciende <= c.m.hora(_corte(c))
    for azar in (None, 7):
        a, b = (r3.datos_de(c, x, r3.PRINCIPAL, azar) for x in (otro, cambiado))
        assert np.array_equal(a[antes], b[antes], equal_nan=True) and not np.allclose(a[~antes], b[~antes], equal_nan=True)
        assert np.array_equal(_notas(c, a)[antes], _notas(c, b)[antes])
        # Se miden en monedas de su lista que siguen vivas, y no se parecen a los datos propios
        elegidas = r3.monedas_en(c, otro, azar)
        assert (otro.m.muere[elegidas] > c.enciende).all() and (otro.m.muere < len(otro.meses)).any()
        assert all(k in otro.puestos[otro.meses[t]] for k, t in zip(elegidas, c.enciende))
        assert a.shape == propios.shape and abs(np.corrcoef(a[100:, 0], propios[100:, 0])[0, 1]) < 0.2
        assert np.array_equal(r3.datos_de(c, c, r3.PRINCIPAL, azar), propios, equal_nan=True)


def test_la_moneda_prestada_no_dice_cual_era():
    # R3S-01: si el dato 1 y el 3 son iguales, los datos salieron de BTC. Con la moneda del mismo puesto, eso delata que la
    # señal era de BTC o de ETH. Con la pareja al azar, no
    c, otro = _caso(UNO), _caso(OTRO)
    grande = c.senales['moneda'].isin([c.m.monedas.index('BTC'), c.m.monedas.index('ETH')]).to_numpy()
    delata = {}
    for azar in (None, 7):
        datos = r3.datos_de(c, otro, r3.PRINCIPAL, azar)
        iguales = datos[:, 0] == datos[:, 2]
        assert 15 < iguales.sum() < 100
        delata[azar] = grande[iguales].mean()
    assert delata[None] > 0.8 and delata[7] < 0.2 and grande.mean() < 0.1


def test_parejas_a_mano():
    # Dos meses de tres horas. En el primero la lista son las monedas 0 a 29, y en el segundo, 10 a 39. La moneda 12 muere en
    # la hora 4: en esa hora ya no presta, y su puesto usa la siguiente
    dos_meses = np.array([np.arange(30), np.arange(10, 40)])
    vive = SimpleNamespace(muere=np.where(np.arange(40) == 12, 4, 99), hora=lambda _: 0)
    otro = SimpleNamespace(puestos=dos_meses, meses=np.repeat([0, 1], 3), m=vive)
    c = SimpleNamespace(senales=pd.DataFrame({'puesto': np.tile(np.arange(30), 3)}), enciende=np.repeat([1, 3, 4], 30))
    uno, dos, tres = r3.monedas_en(c, otro).reshape(3, 30)
    assert np.array_equal([uno, dos], dos_meses) and np.array_equal(tres, np.where(dos == 12, 13, dos))
    vistas = set()
    for azar in range(40):
        uno, dos, tres = r3.monedas_en(c, otro, azar).reshape(3, 30)
        assert np.array_equal([np.sort(uno), np.sort(dos)], dos_meses)          # en cada mes, una distinta por puesto
        assert np.array_equal(tres, np.where(dos == 12, np.roll(dos, -1), dos))         # la que muere, por la siguiente
        assert np.array_equal(r3.monedas_en(c, otro, azar), [*uno, *dos, *tres])        # el sorteo queda fijo desde antes
        assert not np.array_equal(uno + 10, dos)                                # y es otro cada mes
        vistas.add(tuple(uno))
    assert len(vistas) == 40
    # B41: una lista incompleta o con una moneda repetida detiene el programa, aunque ese mes no haya ninguna señal
    solo_en_el_primero = SimpleNamespace(senales=c.senales[:30], enciende=c.enciende[:30])
    falta, repetida = dos_meses.copy(), dos_meses.copy()
    falta[1, 29], repetida[1, 29] = -1, 10
    muertas = SimpleNamespace(muere=np.zeros(40, dtype=int), hora=lambda _: 0)
    for azar in (None, 7):
        for malo in ({'puestos': falta}, {'puestos': repetida}, {'puestos': dos_meses[:, :29]}, {'m': muertas}):
            _debe_fallar(lambda x=malo: r3.monedas_en(solo_en_el_primero, SimpleNamespace(**vars(otro) | x), azar))
    # Los meses anteriores a enero de 2020 no tienen lista, y no cuentan
    sin_2019 = SimpleNamespace(muere=vive.muere, hora=lambda _: 3)
    vacia = np.array([np.full(30, -1), dos_meses[1]])
    despues = SimpleNamespace(senales=c.senales[30:60], enciende=c.enciende[30:60])
    assert np.array_equal(r3.monedas_en(despues, SimpleNamespace(puestos=vacia, meses=otro.meses, m=sin_2019)), dos_meses[1])


def test_aprende_solo_de_lo_que_ya_se_cerro():
    c = _caso(UNO)
    datos, i = _propios(c), r3.primer_mes(c) + 6
    a, b = c.bordes[i], c.bordes[i + 1]
    este_mes = (c.enciende >= a) & (c.enciende < b)
    base = _notas(c, datos)[este_mes]
    sin_saber = np.where((c.venta >= a) | (c.venta < 0), 99.0, c.resultado)      # lo que se cierra desde esa hora
    assert np.array_equal(_notas(c._replace(resultado=sin_saber), datos)[este_mes], base) and este_mes.sum() > 3
    k = np.flatnonzero(c.venta == c.venta[c.venta < a].max())[0]                 # la última que sí se conocía
    otro = c.resultado.copy()
    otro[k] = 5 if otro[k] < 2 else -1
    assert not np.array_equal(_notas(c._replace(resultado=otro), datos)[este_mes], base)
    # Lo mismo en el definitivo
    h = _historia(UNO)

    def definitivas(resultado: np.ndarray) -> np.ndarray:
        return m3.calificar(replace(h, senales=h.senales.assign(resultado=resultado)), datos)[0][este_mes]
    assert np.allclose(definitivas(c.resultado), 100 * base) and np.array_equal(definitivas(sin_saber), definitivas(c.resultado))
    assert not np.array_equal(definitivas(otro), definitivas(c.resultado))


# =============================================================================
# EL MODELO
# =============================================================================

def _inventados(n: int = 400, semilla: int = 0) -> tuple[np.ndarray, ...]:
    """Datos, resultados, ventas, encendidos y bordes de mes, sin mercado de por medio."""
    g = np.random.default_rng(semilla)
    datos = g.normal(size=(n, 7)) * [1, 5, 0.1, 3, 1, 2, 1] + [0, 9, 0, 0, -4, 0, 1]
    resultado = np.where(g.random(n) < 0.6, -1, g.exponential(3, n)) + 0.4 * datos[:, 0]
    enciende, bordes = np.sort(g.integers(0, 6 * 720, n)), np.arange(7) * 720
    venta = enciende + g.integers(1, 200, n)
    al_borde = np.flatnonzero((enciende > bordes[4] - 100) & (enciende < bordes[4]))
    venta[al_borde] = bordes[4]                                         # se cierran en la primera hora del mes: no se saben
    return datos, resultado, venta, enciende, bordes


def _calificar(datos: np.ndarray, resultado: np.ndarray, venta: np.ndarray, enciende: np.ndarray, bordes: np.ndarray,
               primero: int, freno: int, tope: int) -> np.ndarray:
    """modelo_ronda3.calificar, con los argumentos y la escala de exploracion_ronda3.poner_notas."""
    horas = pd.date_range('2022-01-01', periods=bordes[-1], freq='h')
    s = pd.DataFrame({'enciende': enciende, 'compra': np.where(venta >= 0, enciende + 1, -1), 'venta': venta, 'resultado': resultado})
    h = SimpleNamespace(senales=s, meses=np.searchsorted(bordes, np.arange(len(horas)), 'right') - 1, empieza=bordes[primero],
                        del_examen=enciende >= bordes[primero], mercado=SimpleNamespace(horas=horas))
    nota = m3.calificar(h, datos, m3.Numeros(freno=freno, tope=tope))[0]
    assert np.array_equal(np.isnan(nota), enciende < bordes[primero])
    return np.nan_to_num(nota, nan=50) / 100


MODELOS = (r3.poner_notas, _calificar)                                  # los dos programas


def test_el_modelo_es_el_de_las_reglas():
    # La misma suma de puntos por otro camino: mínimos cuadrados con siete filas más, que son el freno
    datos, resultado, venta, enciende, bordes = _inventados()
    for poner_notas in MODELOS:
        nota = poner_notas(datos, resultado, venta, enciende, bordes, 4, freno=300, tope=5)
        assert (nota[enciende < bordes[4]] == 0.5).all()
        for i in (4, 5):
            aprende = venta < bordes[i]
            x, y = datos[aprende], np.clip(resultado[aprende], -2, 5)
            centro, ancho = x.mean(axis=0), np.sqrt(((x - x.mean(axis=0)) ** 2).mean(axis=0))
            z = np.clip((x - centro) / ancho, -3, 3)
            filas, meta = np.vstack([z, math.sqrt(300) * np.eye(7)]), np.r_[y - y.mean(), np.zeros(7)]
            puntos = np.linalg.lstsq(filas, meta, rcond=None)[0]
            for k in np.flatnonzero((enciende >= bordes[i]) & (enciende < bordes[i + 1]))[:20]:
                suyo = (np.clip((datos[k] - centro) / ancho, -3, 3) * puntos).sum()
                assert math.isclose(nota[k], np.mean((z * puntos).sum(axis=1) < suyo), abs_tol=1e-9)


def test_la_escala_de_un_dato_no_cambia_la_nota():
    # R3S-05: es el ejemplo de ChatGPT. Dos datos que solo valen −1 y +1, y otros cinco que no dicen nada
    g, n = np.random.default_rng(0), 200
    x1, x2 = np.tile([-1.0, 1.0], n // 2), np.repeat([-1.0, 1.0], n // 2)
    base = np.linalg.qr(np.column_stack([np.ones(n), x1, x2]))[0]
    otros = g.normal(size=(n, 5))
    datos = np.vstack([np.column_stack([x1, x2, otros - base @ (base.T @ otros)]), [-0.6, 1, 0, 0, 0, 0, 0]])
    resultado, venta = np.r_[0.5 * x1 + 0.7 * x2, np.nan], np.r_[np.full(n, 50), -1]
    enciende = np.r_[np.zeros(n, dtype=int), 120]

    for poner_notas in MODELOS:
        notas = [poner_notas(datos * np.r_[1, escala, np.ones(5)], resultado, venta, enciende, np.array([0, 100, 200]), 1,
                             freno=300, tope=5)[-1] for escala in (1, 1e-10, 1e10)]
        assert notas == [0.75] * 3


def test_un_dato_que_no_cambia_no_cuenta():
    # R3S-05: si fue siempre igual, no suma ni resta ese mes, tampoco si después cambia. Es como si no estuviera
    datos, resultado, venta, enciende, bordes = _inventados()
    este_mes = (enciende >= bordes[4]) & (enciende < bordes[5])

    quieto = np.where(enciende < bordes[4], 0.3, 1e6)                   # por el redondeo, su desviación sale 1e-15 y no cero
    datos[::50, 0] = 40                                                 # al limitarlos, la media de esa columna ya no es cero
    datos[:, 3] = quieto
    assert 0 < datos[venta < bordes[4]].std(axis=0)[3] < 1e-14 and este_mes.sum() > 20
    for poner_notas in MODELOS:
        def notas(d: np.ndarray) -> np.ndarray:
            return poner_notas(d, resultado, venta, enciende, bordes, 4, freno=300, tope=5)[este_mes]
        assert np.array_equal(notas(datos), notas(np.delete(datos, 3, axis=1)))
        assert (notas(np.tile(quieto[:, None], 7)) == 0.5).all()        # si no cambió ninguno, el modelo no tiene opinión


def test_notas_de_los_casos_raros():
    # R3R-08: empates, datos que faltan y pocos ejemplos
    datos, resultado, venta, enciende, bordes = _inventados()
    falta = datos.copy()
    falta[::7, 2] = np.nan
    otro = np.where(np.arange(len(datos)) % 7 == 0, 1e6, resultado)
    cerradas = np.cumsum(venta < bordes[4])                             # cuántas se habían cerrado al empezar el mes 4
    assert r3.MINIMO_PARA_APRENDER == m3.MINIMO_DE_EJEMPLOS == 200 < cerradas[-1]
    for poner_notas in MODELOS:
        def notas(d=datos, r=resultado, v=venta) -> np.ndarray:
            return poner_notas(d, r, v, enciende, bordes, 4, freno=300, tope=5)
        assert (notas(np.ones_like(datos)) == 0.5).all()                # un modelo sin opinión pone 50 a todas
        assert (notas(falta)[::7] == 0.5).all() and np.isfinite(notas(falta)).all()
        assert np.array_equal(notas(falta), notas(falta, otro))         # las que tienen un dato que falta tampoco enseñan
        assert np.isfinite(notas(v=np.where(cerradas <= 200, venta, -1))).all()         # con 200 ejemplos alcanza
        assert '199 ejemplos' in _debe_fallar(lambda: notas(v=np.where(cerradas <= 199, venta, -1)))
        for malo in (np.nan, np.inf):                                   # una operación cerrada siempre tiene resultado
            assert 'sin resultado' in _debe_fallar(lambda x=malo: notas(r=np.r_[x, resultado[1:]]))
    # Y toda señal del examen tiene nota
    with _con(m3.Modelo, nota=lambda self, d: np.full(len(d), np.nan)):
        assert 'sin nota' in _debe_fallar(lambda: _calificar(datos, resultado, venta, enciende, bordes, 4, 300, 5))


def notas_a_mano(datos: np.ndarray, s: pd.DataFrame, horas: pd.DatetimeIndex, freno: float, tope: float,
                 **_) -> tuple[np.ndarray, list[dict]]:
    """Segunda versión del modelo. La usa también auditorias/herramientas/rehacer_mercado.py.

    Args:
        s: enciende, compra, venta y resultado de cada señal.

    Returns:
        (la nota de 0 a 100 de cada señal desde enero de 2022; lo que se sabía al empezar cada mes).
    """
    enciende, compra, venta = (s[x].tolist() for x in ('enciende', 'compra', 'venta'))
    y, completa = np.minimum(np.maximum(s['resultado'].to_numpy(), -2), tope), ~np.isnan(datos).any(axis=1)
    nota, meses = np.full(len(y), np.nan), []
    for mes in pd.date_range('2022-01-01', '2025-11-01', freq='MS'):
        a, b = horas.searchsorted(mes), horas.searchsorted(mes + pd.offsets.MonthBegin(1))
        cerradas = [i for i in range(len(y)) if 0 <= venta[i] < a]
        aprende = [i for i in cerradas if completa[i]]
        abiertas = [compra[i] for i in range(len(y)) if 0 <= compra[i] < a and not 0 <= venta[i] < a]
        x, ganado = datos[aprende], y[aprende]
        centro = x.sum(axis=0) / len(x)
        ancho = np.sqrt(((x - centro) ** 2).sum(axis=0) / len(x))
        z = np.clip((x - centro) / ancho, -3, 3)
        # La regresión con freno, como mínimos cuadrados con siete filas más
        filas, meta = np.vstack([z, math.sqrt(freno) * np.eye(7)]), np.r_[ganado - ganado.mean(), np.zeros(7)]
        puntos = np.linalg.lstsq(filas, meta, rcond=None)[0]
        nuevas = [i for i in range(len(y)) if a <= enciende[i] < b]
        for i in nuevas:
            if not completa[i]:
                nota[i] = 50
                continue
            suyo = (np.clip((datos[i] - centro) / ancho, -3, 3) * puntos).sum()
            igual = np.isclose(z @ puntos, suyo, rtol=0, atol=1e-13)
            nota[i] = 100 * ((z @ puntos < suyo) & ~igual).mean() + 50 * igual.mean()
        meses.append({'mes': mes, 'cerradas': len(cerradas), 'ejemplos': len(aprende), 'abiertas': len(abiertas),
                      'abierta_desde': horas[min(abiertas)] if abiertas else pd.NaT,
                      'dias_abiertas': sum(a - x for x in abiertas) / len(abiertas) / 24 if abiertas else math.nan,
                      'puntos': puntos, 'senales': len(nuevas), 'sin_algun_dato': sum(not completa[i] for i in nuevas),
                      'memoria': tercios_a_mano(z @ puntos, ganado)})
    return nota, meses


def tercios_a_mano(valor: np.ndarray, ganado: np.ndarray) -> list[float]:
    """Lo que ganó en promedio cada tercio. En las que empatan, la ganancia media de su grupo."""
    grupos: dict[float, list[float]] = {}
    for v, g in zip(valor, ganado):
        if not math.isnan(g):
            grupos.setdefault(v, []).append(g)
    en_orden = [sum(g) / len(g) for v in sorted(grupos) for g in [grupos[v]] * len(grupos[v])]
    corte = [len(en_orden) // 3 + (k < len(en_orden) % 3) for k in range(3)]         # los que sobran van en los primeros
    a, b = corte[0], corte[0] + corte[1]
    return [sum(x) / len(x) for x in (en_orden[:a], en_orden[a:b], en_orden[b:])]


def test_las_notas_y_lo_que_se_aprendio_cada_mes():
    # Los 47 meses, con la principal y con los números más distintos, y con datos que faltan en 2021 y en 2023
    h = _historia(UNO)
    for n in (m3.PRINCIPAL, m3.Numeros(corta=24, racha=16, freno=240, tope=4), m3.Numeros(larga=108, freno=360, tope=6)):
        datos = m3.siete_datos(h, n)
        for anio in ('2021', '2023'):
            datos[h.senales['enciende'].searchsorted(h.mercado.hora(pd.Timestamp(f'{anio}-05-01')))][2] = np.nan
        nota, meses = m3.calificar(h, datos, n)
        a_mano, sabido = notas_a_mano(datos, h.senales, h.mercado.horas, n.freno, n.tope)
        assert np.allclose(nota, a_mano, rtol=0, atol=1e-9, equal_nan=True) and np.isfinite(nota).sum() == h.del_examen.sum()
        assert len(meses) == 47 and meses['sin_algun_dato'].sum() == 1 and (meses['cerradas'] - meses['ejemplos'] > 1).all()
        for fila, suya in zip(meses.to_dict('records'), sabido):
            assert np.allclose([fila[f'puntos {d}'] for d in m3.DATOS], suya.pop('puntos'), atol=1e-12)
            assert np.allclose([fila[f'memoria_{x}'] for x in ('bajo', 'medio', 'alto')], suya.pop('memoria'), atol=1e-12)
            if suya['abiertas'] == 0:                               # nada abierto al empezar el mes: no hay desde cuándo
                assert pd.isna(fila['abierta_desde']) and math.isnan(fila['dias_abiertas'])
                del suya['abierta_desde'], suya['dias_abiertas']
            assert all(fila[k] == x or math.isclose(fila[k], x, rel_tol=1e-12) for k, x in suya.items()), (fila, suya)
        assert 0 < (meses['abiertas'] == 0).sum() < 10


def test_los_numeros_son_los_de_las_reglas():
    # Los que se escogieron y sus variantes, leídos de la tabla del documento
    texto = (AQUI / 'docs' / 'HIPOTESIS_RONDA3.md').read_text(encoding='utf-8')
    tabla = [[c.strip() for c in x.split('|')[1:-1]] for x in texto.partition('| Principal | Variantes |')[2].splitlines()[2:7]]
    filas = [(int(re.search(r'\d+', principal)[0]), *map(int, re.findall(r'\d+', v))) for _, principal, v in tabla]
    assert filas == [(30, 24, 36), (90, 72, 108), (20, 16, 24), (300, 240, 360), (5, 4, 6)]
    principal, esperadas = asdict(m3.PRINCIPAL), {}
    for (nombre, x), (de_la_tabla, *otros) in zip(principal.items(), filas, strict=True):
        assert x == de_la_tabla
        esperadas |= {f'{nombre} {y}': m3.Numeros(**principal | {nombre: y}) for y in otros}
    assert m3.variantes_del_modelo() == esperadas and len(esperadas) == 10
    assert [asdict(m3.PRINCIPAL) | v for v in r3.VARIANTES] == [asdict(v) for v in esperadas.values()]
    # Con nota 0 no se arriesga nada, con 25 la mitad, con 50 lo normal y con 100 el doble
    assert m3.peso(np.array([0, 25, 50, 100])).tolist() == [0, 0.5, 1, 2]
    assert v2.PRINCIPAL.riesgo == RiesgoCartera(por_operacion=0.01 / 30, total=0.01)
    assert v3.RIESGO_GRANDES_CON_NOTAS == RiesgoCartera(por_operacion=0.0025, total=0.01)
    assert v2.COMPARACION.riesgo == RiesgoCartera(por_operacion=0.005, total=0.01)
    assert v3.CAROS == CostosCartera(0.0015, 0.00075, 0.0015) and v3.NUEVAS == 12 and v3.GIROS_EXIGIDOS == 0.975
    assert len(v3.EXAMEN) == 34_320 and len(v3.DIAS) == 1430 and np.bincount(v3.MES).tolist()[:3] == [31, 28, 31]
    fechas = [str(x)[:10] for x in (m3.HISTORIA, m3.APRENDE, m3.EMPIEZA, m3.FIN)]
    assert fechas == ['2019-10-01', '2020-01-01', '2022-01-01', '2025-11-30']


# =============================================================================
# LA CUENTA Y EL SHARPE
# =============================================================================

def test_cuenta_con_pesos():
    c = _caso(UNO)
    s, unos = c.senales, np.ones(len(c.senales))
    normal = simular(c.m, s)
    assert all(np.array_equal(a, b, equal_nan=True) for a, b in zip(r3.cuenta(c.m, s, unos), normal))
    mitad = simular(c.m, s, riesgo=RiesgoCartera(por_operacion=0.01 / 60))
    assert np.allclose(r3.cuenta(c.m, s, unos / 2)[0], mitad[0], rtol=1e-12)
    algunas = np.arange(len(s)) % 3 > 0                                 # con nota cero no se compra
    sin_ellas = simular(c.m, s[algunas], CostosCartera().por(1.5))
    assert np.array_equal(r3.cuenta(c.m, s, algunas * 1.0, CostosCartera().por(1.5))[0], sin_ellas[0])
    for malo in (np.nan, np.inf, -0.1):                                 # R3R-08: antes una nota indefinida borraba la señal
        _debe_fallar(lambda x=malo: r3.cuenta(c.m, s, np.r_[x, unos[1:]]))
    _debe_fallar(lambda: r3.cuenta(c.m, s, unos, CostosCartera(prob_stop_al_minimo=0.5)))      # R3S-03: antes no hacía caso


def _capital(rendimientos: np.ndarray) -> np.ndarray:
    """Capital hora por hora de una cuenta que cambia una vez al día."""
    return np.repeat(20_000 * np.cumprod(1 + rendimientos), 24)


def test_sharpe_con_las_protecciones_de_la_ronda_2():
    # R3R-12: un residuo de redondeo no es una ganancia
    quieta, x = np.full(len(r3.EXAMEN), 20_000.0), np.random.default_rng(0).normal(0.001, 0.01, 1430)
    for sharpe, diarios in ((r3.sharpe, r3.diarios), (v3.sharpe_anual, v3.rendimientos_de)):
        assert sharpe(diarios(quieta, r3.EXAMEN)) == 0
        assert sharpe(diarios(np.r_[quieta[:-1], 20_000.000000000004], r3.EXAMEN)) == 0
        _debe_fallar(lambda: sharpe(np.full(1430, 0.001)))              # se movió, pero sin variar
        _debe_fallar(lambda: sharpe(np.r_[x[1:], np.nan]))
        assert np.allclose(diarios(_capital(x), r3.EXAMEN), x, atol=1e-12)
        assert math.isclose(sharpe(x), x.mean() / x.std(ddof=1) * math.sqrt(365))


def test_una_cuenta_con_todas_sus_horas():
    # R3S-02: antes una cuenta sin un día entero pasaba, porque solo se miraba que las horas fueran múltiplo de 24
    horas, capital = r3.EXAMEN, _capital(np.where(np.arange(1430) % 2 == 0, -0.002, 0.001))
    al_reves = np.r_[1, 0, np.arange(2, len(horas))]
    for diarios in (r3.diarios, v3.rendimientos_de):
        assert len(horas) == 34_320 and len(diarios(capital, horas)) == 1430 and v3.EXAMEN.equals(horas)
        for quedan in (slice(1, None), slice(24, None), slice(None, -24), np.r_[0, np.arange(len(horas) - 1)], al_reves):
            assert 'horas' in _debe_fallar(lambda x=quedan: diarios(capital[x], horas[x]))
        assert 'horas' in _debe_fallar(lambda: diarios(capital[:-24], horas))
        assert 'horas' in _debe_fallar(lambda: diarios(capital, horas + pd.Timedelta(days=1)))
        for malo in (np.nan, np.inf):
            assert 'indefinido' in _debe_fallar(lambda x=malo: diarios(np.r_[capital[:100], x, capital[101:]], horas))


# =============================================================================
# LAS COMPARACIONES Y LA DECISIÓN
# =============================================================================

def test_giros_y_cambios():
    # Con 100 señales, los giros van de 5 a 95 lugares
    for programa in (r3, v3):
        assert list(programa.distancias(100)) == list(range(5, 96)) and list(programa.distancias(7)) == [1, 2, 3, 4, 5, 6]
    for n in range(2, 2000):                                            # con enteros, para que el redondeo no quite ninguno
        assert v3.distancias(n) == range(min(k for k in range(n // 20, n) if 20 * k >= n), n - max(1, -(-n // 20)) + 1), n
    # Cada giro es la misma vuelta, empezando en otro lugar, y no se repite ninguno
    nota, vueltas = np.random.default_rng(0).permutation(40), [tuple(x) for x in v3.giros(np.arange(40))]
    assert len(set(vueltas)) == len(vueltas) == 37 and all(np.array_equal(np.diff(x) % 40, np.ones(39)) for x in vueltas)
    assert {x[0] for x in vueltas} == set(range(2, 39)) and next(v3.giros(nota)).tolist() == [*nota[-2:], *nota[:-2]]
    nota, hora = np.array([0.2, 0.4, 0.9, 0.5, 0.7, 0.3]), np.array([10, 10, 12, 15, 15, 15])
    # Girar por hora: la media de la hora 15, 0,5, pasa a la 10. Cada señal conserva su diferencia con la de su hora
    girada = next(r3.girar_por_hora(nota, hora))
    assert np.allclose(girada, [0.4, 0.6, 0.3, 0.9, 1.0, 0.7])          # 0,9 + 0,2 no cabe: queda en 1
    # Cambiar en la hora: cada hora conserva sus notas, y la señal que está sola no cambia
    for repartir in (r3.cambiar_en_la_hora, v3.repartos_en_la_hora):
        todas = [tuple(x) for x in repartir(nota, hora)]
        assert len(todas) == 200 and len(set(todas)) == 12
        assert all(sorted(x[:2]) == [0.2, 0.4] and x[2] == 0.9 and sorted(x[3:]) == [0.3, 0.5, 0.7] for x in todas)


def test_tercios():
    for tercios, superados, sin_medir in ((r3.tercios, r3.aciertos_superados, [None] * 3), (m3.tercios, v3.aciertos_superados, None),
                                          (tercios_a_mano, v3.aciertos_superados, None)):
        # Tres tercios de dos señales. La última no se cerró, y no cuenta
        nota, resultado = np.array([0.1, 0.9, 0.5, 0.2, 0.8, 0.6, 0.99]), np.array([-1, 4, 0, -1, 2, 1, np.nan])
        assert tercios(nota, resultado) == [-1, 0.5, 3] and superados(nota, resultado) == 1
        al_reves = np.array([0.9, 0.1, 0.5, 0.8, 0.2, 0.4]), np.array([-1, 4, 0, -1, 2, 1])
        assert tercios(*al_reves) == [3, 0.5, -1] and superados(*al_reves) == 0
        # B30: con la misma nota, el orden de llegada no puede inventar una diferencia. Un empate se reparte entre dos tercios
        resultado = np.array([-1.0, -1, 0, 0, 5, 5])
        assert np.allclose(tercios(np.full(6, 0.5), resultado), 4 / 3)
        assert tercios(np.array([0.1, 0.5, 0.5, 0.5, 0.5, 0.9]), resultado) == [0, 1, 3]
        # B42: en los giros cada señal conserva su propia ganancia. Promediando las empatadas daría 1
        assert superados(np.array([10.0, 50, 50, 50, 50, 90]), np.array([0.0, 5, 3, 1, 4, 2])) == 0.4
        # B31: con menos de tres señales cerradas no se puede medir
        if tercios is tercios_a_mano:
            continue
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            for cerradas in (0, 2):
                pocas = np.where(np.arange(5) < cerradas, 1.0, np.nan)
                assert tercios(np.arange(5.0), pocas) == sin_medir and superados(np.arange(5.0), pocas) is None


def test_sin_los_mejores_meses():
    # La mejora de tres días en tres meses (ChatGPT, 7.3): sin esos meses las dos cuentas son iguales
    base = np.where(np.arange(1430) % 2 == 0, -0.002, 0.002)
    dias, nueva = r3.EXAMEN[::24], base.copy()
    nueva[dias.isin(pd.to_datetime(['2022-01-15', '2023-05-15', '2024-09-15']))] += 0.01
    programas = r3.sin_los_mejores_meses, v3.mejora_sin_los_mejores
    assert r3.sharpe(nueva) - r3.sharpe(base) > 0.19 and [f(nueva, base) for f in programas] == [0, 0]
    limite = intervalo_diferencia(nueva, base, dias, sortear_meses(47))['limite_inferior']
    assert limite > 0.06                                                # y aun así el intervalo queda por encima de cero
    nueva[dias == '2025-02-10'] += 0.004                                # un cuarto mes, con menos ventaja, sí se queda
    quedan = ~dias.strftime('%Y-%m').isin(['2022-01', '2023-05', '2024-09'])
    for f in programas:
        assert math.isclose(f(nueva, base), r3.sharpe(nueva[quedan]) - r3.sharpe(base[quedan])) and f(nueva, base) > 0
    # Lo que puso cada mes, con la suma de los rendimientos de sus días
    ventaja = v3.ventaja_de_cada_mes(nueva, base)
    assert len(ventaja) == 47 and np.isclose(ventaja.sum(), 0.034)
    assert np.allclose(ventaja[[0, 16, 32, 37]], [0.01, 0.01, 0.01, 0.004])


JUSTO = {'sharpe_sin_notas': 0.5, 'sharpe_con_notas': 0.7, 'limite_inferior': 0.01, 'limite_superior': 0.4,
         'giros_superados': 0.975, 'mejora_con_costos': 0.1, 'variantes_que_mejoran': 10}


def test_decidir():
    assert r3.decidir(JUSTO) == 'mejora demostrada'
    for falla in ({'limite_inferior': 0.0}, {'giros_superados': 0.974}, {'mejora_con_costos': 0.0},
                  {'variantes_que_mejoran': 9}):
        assert r3.decidir(JUSTO | falla) == 'mejora sin demostrar', falla
    assert r3.decidir(JUSTO | {'sharpe_con_notas': 0.5}) == 'no mejora'
    # R3R-01: perder menos es ayudar, pero no alcanza para entrar al sistema. Son las cifras del mercado que citó ChatGPT
    assert r3.decidir(JUSTO | {'sharpe_sin_notas': -0.4291, 'sharpe_con_notas': -0.2089}) == 'mejora demostrada'
    gana = {'ganancia': 10.0, 'ganancia_con_costos': 5.0, 'parada': False, 'parada_con_costos': False}
    assert r3.gana_dinero(gana)
    for falla in ({'ganancia': 0.0}, {'ganancia_con_costos': -1.0}, {'parada': True}, {'parada_con_costos': True}):
        assert not r3.gana_dinero(gana | falla), falla


def test_una_cifra_indefinida_no_es_un_veredicto():
    # R3S-02: antes un límite indefinido daba «mejora sin demostrar», y un Sharpe indefinido, «no mejora»
    for cifra in ('sharpe_sin_notas', 'sharpe_con_notas', 'limite_inferior', 'limite_superior', 'giros_superados',
                  'mejora_con_costos'):
        for malo in (np.nan, np.inf, -np.inf):
            _debe_fallar(lambda x={cifra: malo}: r3.decidir(JUSTO | x))
    for malo in (np.nan, np.inf, -1, 9.5, 11):                          # B40: son diez variantes
        _debe_fallar(lambda x=malo: r3.decidir(JUSTO | {'variantes_que_mejoran': x}))
    gana = {'ganancia': 10.0, 'ganancia_con_costos': 5.0, 'parada': False, 'parada_con_costos': False}
    for cual in ('ganancia', 'ganancia_con_costos'):
        for malo in (np.nan, np.inf):
            _debe_fallar(lambda x={cual: malo}: r3.gana_dinero(gana | x))
    # El ejemplo de ChatGPT: en los sorteos en que no sale el primer mes, la cuenta A se mueve sin variar
    a, b = np.full(1430, 0.0001), np.where(np.arange(1430) % 2 == 0, -0.002, 0.001)
    a[0] = 0.0003
    x = intervalo_diferencia(a, b, r3.EXAMEN[::24], sortear_meses(47))
    assert r3.sharpe(a) > 0 > r3.sharpe(b) and np.isnan(x['limite_inferior'])
    _debe_fallar(lambda: r3.decidir(JUSTO | {'limite_inferior': x['limite_inferior'], 'limite_superior': x['intervalo'][1]}))


CIFRAS = {'sharpe_sin_notas': 0.5, 'sharpe_con_notas': 0.7, 'limite_inferior': 0.01, 'limite_superior': 0.4, 'giros_superados': 0.975,
          'mejora_con_costos': 0.1, 'mejoras': dict.fromkeys(m3.variantes_del_modelo(), 0.01), 'ganancia': 10.0,
          'ganancia_con_costos': 5.0, 'parada': '', 'parada_con_costos': '', 'sharpe_btc_eth': 0.6}


def test_la_decision_del_definitivo():
    todo_bien = {'intervalo': True, 'giros': True, 'costos': True, 'variantes': True}
    assert v3.decidir(CIFRAS) == 'mejora demostrada' and v3.condiciones(CIFRAS) == todo_bien
    assert list(v3.segunda_pregunta(CIFRAS).values()) == [True] * 3
    una_en_cero = CIFRAS['mejoras'] | {'tope 6': 0.0}
    for condicion, falla in (('intervalo', {'limite_inferior': 0.0}), ('intervalo', {'limite_inferior': 5e-10}),
                             ('giros', {'giros_superados': 0.974}), ('costos', {'mejora_con_costos': 0.0}),
                             ('variantes', {'mejoras': una_en_cero})):
        c = CIFRAS | falla
        assert v3.decidir(c) == 'mejora sin demostrar' and v3.condiciones(c) == todo_bien | {condicion: False}, falla
        assert list(v3.segunda_pregunta(c).values()) == [False, True, True]
    for igual in (0.5, 0.5 + 1e-10, 0.4):                               # un empate que movió el redondeo no es mejorar
        assert v3.decidir(CIFRAS | {'sharpe_con_notas': igual}) == 'no mejora'
    # R3R-01: perder menos es ayudar, pero no alcanza para entrar al sistema
    pierde = CIFRAS | {'sharpe_sin_notas': -0.4291, 'sharpe_con_notas': -0.2089, 'ganancia': -900.0}
    assert v3.decidir(pierde) == 'mejora demostrada' and list(v3.segunda_pregunta(pierde).values()) == [True, False, False]
    for falla in ({'ganancia': 0.0}, {'ganancia': 1e-6}, {'ganancia_con_costos': -1.0}, {'parada': '2024-01-05 03:00:00'},
                  {'parada_con_costos': '2024-01-05 03:00:00'}):
        assert list(v3.segunda_pregunta(CIFRAS | falla).values()) == [True, False, True], falla
    assert list(v3.segunda_pregunta(CIFRAS | {'sharpe_btc_eth': 0.7}).values()) == [True, True, False]


def test_sin_todas_las_cifras_el_definitivo_se_detiene():
    # R3S-02 y B40
    for cifra in v3.NECESARIAS + v3.DE_LA_SEGUNDA:
        for malo in (np.nan, np.inf, -np.inf, None):
            assert cifra in _debe_fallar(lambda x={cifra: malo}: v3.segunda_pregunta(CIFRAS | x), RuntimeError)
        falta = {k: x for k, x in CIFRAS.items() if k != cifra}
        assert cifra in _debe_fallar(lambda x=falta: v3.segunda_pregunta(x), RuntimeError)
    assert set(v3.NECESARIAS) == set(r3.NECESARIAS) and set(v3.DE_LA_SEGUNDA) == {'ganancia', 'ganancia_con_costos', 'sharpe_btc_eth'}
    for nombre in CIFRAS['mejoras']:
        for malo in (np.nan, np.inf):
            mala = CIFRAS | {'mejoras': CIFRAS['mejoras'] | {nombre: malo}}
            assert nombre in _debe_fallar(lambda x=mala: v3.decidir(x), RuntimeError)
        nueve = {k: x for k, x in CIFRAS['mejoras'].items() if k != nombre}
        for otras in (nueve, nueve | {'freno 1': 1.0}, CIFRAS['mejoras'] | {'freno 1': 1.0}):
            assert 'diez' in _debe_fallar(lambda x=otras: v3.decidir(CIFRAS | {'mejoras': x}), RuntimeError)


# =============================================================================
# LA PRIMERA ETAPA COMPLETA
# =============================================================================

def _por_otro_camino(m: Mercado, s: pd.DataFrame, costos: CostosCartera, riesgo: RiesgoCartera, desde: int) -> dict:
    """Todo lo que se informa de una cuenta, con la segunda versión del motor (tests_ronda2._cuenta_simple)."""
    curva, operaciones = t2._cuenta_simple(m, s, costos, riesgo, desde)
    capital, cuantas = np.array(curva), len(curva)
    pesos = list(s['peso']) if 'peso' in s else [1.0] * len(s)
    abierto, dinero, posiciones, pedidas, concedido, reducidas = np.zeros(cuantas), np.zeros(cuantas), np.zeros(cuantas), 0, 0.0, 0
    for k, x in operaciones.items():
        if 'entra' not in x:
            continue
        a, b, antes = x['entra'] - desde, x.get('sale', desde + cuantas) - desde, capital[x['entra'] - 1 - desde]
        for i in range(a, b):                                           # al cierre de cada hora, mientras sigue abierta
            abierto[i] += x['arriesga']
            dinero[i] += x['cuanto'] * m.cierra[x['moneda'], desde + i]
            posiciones[i] += 1
        pedidas, concedido = pedidas + 1, concedido + x['arriesga'] / antes
        reducidas += x['arriesga'] < antes * riesgo.por_operacion * pesos[k] * (1 - 1e-8)
    dias = capital.reshape(-1, 24)[:, -1]
    diarios = dias / np.r_[20_000, dias[:-1]] - 1
    bajo_el_pico = capital / np.maximum.accumulate(np.r_[20_000, capital])[1:]
    finales = [x['final'] for x in operaciones.values()]
    parada = np.flatnonzero(bajo_el_pico <= 0.85 * (1 + 1e-9))
    return {'ganancia': capital[-1] - 20_000, 'sharpe': diarios.mean() / diarios.std(ddof=1) * math.sqrt(365),
            'parada': str(m.horas[desde + parada[0]]) if len(parada) else '', 'caida_maxima_pct': (1 - bajo_el_pico.min()) * 100,
            'operaciones': sum('sale' in x for x in operaciones.values()), 'dias': dias, 'diarios': diarios, 'finales': operaciones,
            'riesgo': {'pedido': sum(pesos) / len(pesos), 'concedido_pct': concedido * 100,
                       'abierto_medio_pct': (abierto / capital).mean() * 100, 'invertido_medio_pct': (dinero / capital).mean() * 100,
                       'horas_sin_nada_pct': (posiciones == 0).mean() * 100, 'compras': pedidas, 'compras_reducidas': reducidas,
                       'sin_comprar_por_nota_cero': finales.count('peso cero'),
                       'sin_comprar_por_espacio': finales.count('sin espacio')}}


def _iguales(una: dict, otra: dict) -> bool:
    """Las mismas cifras, salvo el redondeo de sumar en otro orden."""
    return una.keys() == otra.keys() and all(
        _iguales(x, otra[k]) if isinstance(x, dict) else math.isclose(x, otra[k], rel_tol=1e-7, abs_tol=1e-7)
        if isinstance(x, float) else x == otra[k] for k, x in una.items())


def test_el_riesgo_de_una_cuenta_por_otro_camino():
    # Con pesos exagerados, para que el tope reduzca compras y deje señales por fuera, y con otros en cero
    h, g = _historia(UNO), np.random.default_rng(0)
    s = h.senales[h.del_examen].reset_index(drop=True)
    pesos = np.where(g.random(len(s)) < 0.1, 0.0, g.uniform(0, 8, len(s)))
    vistos = []
    for senales, riesgo in ((s.assign(peso=pesos), RiesgoCartera()), (s, RiesgoCartera(0.005, 0.01)), (s, RiesgoCartera())):
        r = backtest_cartera(h.mercado, senales, riesgo=riesgo, desde=h.empieza)
        a_mano = _por_otro_camino(h.mercado, senales, CostosCartera(), riesgo, h.empieza)['riesgo']
        vistos.append(v3.riesgo_de(v3.Cuenta(senales, riesgo, r)))
        assert _iguales(vistos[-1], a_mano), (vistos[-1], a_mano)
        # Una diferencia que es solo redondeo no es una compra reducida
        casi = replace(r, senales=r.senales.assign(riesgo=r.senales['riesgo'] * (1 - 1e-13)))
        assert v3.riesgo_de(v3.Cuenta(senales, riesgo, casi))['compras_reducidas'] == vistos[-1]['compras_reducidas']
    con_tope, dos, sin_tope = vistos
    assert min(con_tope[x] for x in ('compras_reducidas', 'sin_comprar_por_nota_cero', 'sin_comprar_por_espacio')) > 20, con_tope
    assert dos['sin_comprar_por_espacio'] > 100 and sin_tope['compras'] > 600 and sin_tope['pedido'] == 1


@contextlib.contextmanager
def _pocos_giros() -> Iterator[None]:
    """Con ocho giros y cinco repartos, la primera etapa completa tarda segundos."""
    with _con(v3, distancias=lambda n: range(n // 20 + 1, n - n // 20, n // 9), REPARTOS=5):
        yield


@functools.lru_cache(maxsize=None)
def _validada() -> SimpleNamespace:
    """La primera etapa en el mercado UNO. El registro ya tenía 27 variantes."""
    with _pocos_giros(), tempfile.TemporaryDirectory() as t:
        ruta, avisos = Path(t) / 'r.db', []
        t2._anotar_de_mentira(ruta, 27, 'anteriores')
        informe, tablas = v3.validar(_historia(UNO), avisos.append, ruta=ruta)
        return SimpleNamespace(informe=informe, tablas=tablas, avisos=avisos, registro=leer_registro(ruta))


def test_la_primera_etapa_por_otro_camino():
    # Todo lo que decide y lo que se informa, calculado otra vez. Los giros y las variantes usan el motor rápido, que se
    # compara con el lento en cientos de mercados pequeños (tests_ronda2.py)
    h, x = _historia(UNO), _validada()
    m, desde, c, cuentas = h.mercado, h.empieza, x.informe['cifras'], x.informe['cuentas']
    notas, sabido = notas_a_mano(m3.siete_datos(h), h.senales, m.horas, **asdict(m3.PRINCIPAL))
    s = h.senales.loc[h.del_examen, ['moneda', 'enciende', 'apaga', 'puesto']].reset_index(drop=True)
    nota = notas[h.del_examen]
    todas = m.senales[(480, 240)]
    dos = todas[todas['moneda'].isin([m.monedas.index('BTC'), m.monedas.index('ETH')]) & (todas['enciende'] >= desde)]
    dos = dos.sort_values(['enciende', 'moneda'], ignore_index=True,
                          key=lambda y: y if y.name == 'enciende' else y != m.monedas.index('BTC'))
    sus_notas = np.array([nota[(s['moneda'] == k) & (s['enciende'] == t)].item() for k, t in zip(dos['moneda'], dos['enciende'])])
    normales, caros = CostosCartera(), CostosCartera(0.0015, 0.00075, 0.0015)
    treinta, grandes, mitad = RiesgoCartera(0.01 / 30, 0.01), RiesgoCartera(0.005, 0.01), RiesgoCartera(0.0025, 0.01)
    con = s.assign(peso=nota / 50)
    a_mano = {nombre: _por_otro_camino(m, *caso, desde) for nombre, caso in {
        'sin notas': (s, normales, treinta), 'con notas': (con, normales, treinta), 'BTC y ETH, sin notas': (dos, normales, grandes),
        'BTC y ETH, con notas': (dos.assign(peso=sus_notas / 50), normales, mitad), 'sin notas, costos por 1,5': (s, caros, treinta),
        'con notas, costos por 1,5': (con, caros, treinta)}.items()}
    assert list(cuentas) == list(a_mano)[:4]
    for nombre, y in cuentas.items():
        assert _iguales(y, {k: a_mano[nombre][k] for k in y}), (nombre, y, a_mano[nombre])
    for nombre, y in a_mano.items():
        assert np.allclose(x.tablas['diarios'][nombre], y['diarios'], rtol=0, atol=1e-10), nombre
    assert np.allclose(x.tablas['curva'], np.column_stack([y['dias'] for y in list(a_mano.values())[:4]]), rtol=1e-10)

    # Las cifras de la decisión
    def sharpe(senales: pd.DataFrame, costos: CostosCartera = normales) -> float:
        dias = simular(m, senales, costos, treinta, desde=desde)[0][23::24]
        r = dias / np.r_[20_000, dias[:-1]] - 1
        return r.mean() / r.std(ddof=1) * math.sqrt(365)
    sin_notas, con_notas, sin_caros, con_caros = (a_mano[k] for k in ('sin notas', 'con notas', 'sin notas, costos por 1,5',
                                                                      'con notas, costos por 1,5'))
    intervalo = intervalo_diferencia(con_notas['diarios'], sin_notas['diarios'], x.tablas['curva'].index, sortear_meses(47))
    with _pocos_giros():
        lugares = list(v3.distancias(len(nota)))
    azar = np.random.default_rng(0)
    repartos = [nota[np.lexsort((azar.random(len(nota)), s['enciende']))] for _ in range(5)]
    superados, en_la_hora = (np.mean([sharpe(s.assign(peso=y / 50)) < con_notas['sharpe'] for y in otras])
                             for otras in ([np.roll(nota, k) for k in lugares], repartos))
    mejoras = {}
    for nombre, n in m3.variantes_del_modelo().items():
        otra = notas_a_mano(m3.siete_datos(h, n), h.senales, m.horas, n.freno, n.tope)[0][h.del_examen]
        mejoras[nombre] = sharpe(s.assign(peso=otra / 50)) - sin_notas['sharpe']
    ganado = np.clip(h.senales['resultado'].to_numpy()[h.del_examen], -2, 5)
    ventaja = pd.Series(con_notas['diarios'] - sin_notas['diarios'], x.tablas['curva'].index).resample('MS').sum()
    esperado = {
        'sharpe_sin_notas': sin_notas['sharpe'], 'sharpe_con_notas': con_notas['sharpe'],
        'limite_inferior': intervalo['limite_inferior'], 'limite_superior': intervalo['intervalo'][1], 'giros_superados': superados,
        'mejora_con_costos': con_caros['sharpe'] - sin_caros['sharpe'], 'mejoras': mejoras, 'ganancia': con_notas['ganancia'],
        'ganancia_con_costos': con_caros['ganancia'], 'parada': con_notas['parada'], 'parada_con_costos': con_caros['parada'],
        'sharpe_btc_eth': a_mano['BTC y ETH, sin notas']['sharpe'], 'riesgo_pedido': nota.mean() / 50,
        'riesgo_concedido': con_notas['riesgo']['concedido_pct'] / sin_notas['riesgo']['concedido_pct'],
        'repartos_superados': en_la_hora, 'senales': len(s), 'sin_algun_dato': 0,
        'cerradas_en_2022': int(((h.senales['venta'] >= 0) & (h.senales['venta'] < desde)).sum()),
        'ejemplos_en_2022': sabido[0]['ejemplos']}
    assert _iguales(esperado, {k: c[k] for k in esperado}), (esperado, c)
    assert c.keys() - esperado.keys() == {'mejora_sin_tres_meses', 'tercios', 'aciertos_superados', 'tercios_de_lo_aprendido'}
    mejores = ventaja.nlargest(3).index.strftime('%Y-%m')
    quedan = ~x.tablas['curva'].index.strftime('%Y-%m').isin(mejores)
    sin_ellos = [y[quedan].mean() / y[quedan].std(ddof=1) * math.sqrt(365) for y in (con_notas['diarios'], sin_notas['diarios'])]
    assert math.isclose(c['mejora_sin_tres_meses'], sin_ellos[0] - sin_ellos[1], abs_tol=1e-9)
    assert np.allclose(c['tercios_de_lo_aprendido'], np.mean([y['memoria'] for y in sabido], axis=0))
    with _pocos_giros():
        juntas = [np.corrcoef(np.roll(nota[~np.isnan(ganado)], k), ganado[~np.isnan(ganado)])[0, 1]
                  for k in (0, *v3.distancias(int((~np.isnan(ganado)).sum())))]
    assert c['aciertos_superados'] == np.mean(np.array(juntas[1:]) < juntas[0])
    assert np.allclose(c['tercios'], tercios_a_mano(nota, ganado)) and x.informe['giros'] == len(lugares) == 9
    # Las tablas: lo que puso cada mes, y cada señal con su nota y cómo terminó en las dos cuentas
    assert np.allclose(x.tablas['meses']['ventaja_pct'], ventaja * 100) and len(x.tablas['diarios'].columns) == 16
    t = x.tablas['senales']
    assert len(t) == len(h.senales) and np.allclose(t['nota'], notas, atol=1e-9, equal_nan=True)
    assert np.array_equal(t[list(m3.DATOS)], m3.siete_datos(h), equal_nan=True) and t['puesto'].between(1, 30).all()
    assert t['enciende'].equals(pd.Series(m.horas[h.senales['enciende']], name='enciende'))
    assert np.array_equal(t['venta'].isna(), h.senales['venta'] < 0)
    for nombre, cuenta in (('con_notas', con_notas), ('sin_notas', sin_notas)):
        suyas = t.loc[h.del_examen, [f'{y}_{nombre}' for y in ('final', 'riesgo', 'ganancia')]].to_numpy()
        for k, (final, riesgo, ganancia) in enumerate(suyas):
            y = cuenta['finales'].get(k, {'final': 'sin operar'})
            assert final == y['final'] and math.isclose(riesgo, y.get('arriesga', 0), rel_tol=1e-7), (nombre, k)
            if 'sale' in y:
                gano = y['cuanto'] * (y['a'] * 0.999 - y['de'] * 1.001)
                assert math.isclose(ganancia, gano, rel_tol=1e-6, abs_tol=1e-6)
        assert t.loc[~h.del_examen, f'final_{nombre}'].isna().all()


def test_la_primera_etapa_suma_doce_variantes():
    x = _validada()
    nuevas = x.registro.iloc[27:]
    # En este registro de mentira faltan las dos cuentas sin notas, que son de la ronda 2. Con el de verdad quedan 39
    assert x.informe['variantes_en_el_registro'] == 27 + v3.NUEVAS + 2 and len(nuevas) == 16
    assert nuevas['estrategia'].value_counts().to_dict() == {'tendencia_notas': 13, 'tendencia_cartera': 3}
    con_notas = nuevas[nuevas['estrategia'] == 'tendencia_notas']['parametros'].map(json.loads)
    numeros = [{k: p[k] for k in asdict(m3.PRINCIPAL)} for p in con_notas]
    assert numeros[2:12] == [asdict(n) for n in m3.variantes_del_modelo().values()]
    assert [p['monedas'] for p in con_notas] == [30] * 12 + ['BTC y ETH']
    assert all(json.loads(d)['simulado_desde'] == '2022-01-01 00:00:00' for d in nuevas['datos'])
    # Mientras calcula solo dice por cuál paso va, y lo que entrega se puede guardar tal cual
    assert len(x.avisos) == correr_ronda3.PASOS and not any(re.search(r'\d', a) for a in x.avisos)
    assert json.dumps(x.informe, allow_nan=False) and not v2.cifras_indefinidas(x.informe)
    assert x.informe['huellas']['pruebas'] == v2.version_completa(v3.validar)


def test_con_el_registro_del_proyecto_quedan_39():
    # Una copia del registro de verdad: las cuentas sin notas son las mismas de la ronda 2 en otro período, y no cuentan
    with _pocos_giros(), tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'
        shutil.copy(AQUI / 'registro.db', ruta)
        if v2.ya_validada(ruta, v3.ESTRATEGIA):                         # ya se corrió con los datos reales
            assert contar_intentos(ruta) == 39
            return
        assert contar_intentos(ruta) == 27
        assert v3.validar(_historia(UNO), lambda _: None, ruta=ruta)[0]['variantes_en_el_registro'] == contar_intentos(ruta) == 39
        # Y no se repite, ni en otro registro donde alguien ya empezó
        calculos, otra = [], Path(t) / 'otro.db'
        v2.tomar_turno(otra, 'ronda 3')
        for motivo, donde in (('no se repite', ruta), ('ya empezó', otra)):
            assert motivo in _debe_fallar(lambda: v3.validar(_historia(UNO), calculos.append, ruta=donde), v2.CorridaRechazadaError)
        assert not calculos


def test_un_modelo_sin_opinion_no_mejora_nada():
    # Si los datos no cambian, todas las notas son 50: las dos cuentas son iguales, y ningún empate cuenta como superado
    h = _historia(UNO)
    with _pocos_giros(), tempfile.TemporaryDirectory() as t:
        r, tablas = v3.validar(h, lambda _: None, ruta=Path(t) / 'r.db', medir=lambda n: np.ones((len(h.senales), 7)))
    c = r['cifras']
    assert r['decision'] == 'no mejora' and c['sharpe_con_notas'] == c['sharpe_sin_notas'] and set(c['mejoras'].values()) == {0}
    assert c['giros_superados'] == c['repartos_superados'] == c['aciertos_superados'] == 0
    assert c['riesgo_pedido'] == c['riesgo_concedido'] == 1
    assert c['limite_inferior'] == c['limite_superior'] == c['mejora_sin_tres_meses'] == 0 and len(set(c['tercios'])) == 1
    assert not r['condiciones']['intervalo'] and (tablas['senales'].loc[h.del_examen, 'nota'] == 50).all()


def test_decide_el_limite_mas_exigente():
    # Si hay sorteos con una cuenta quieta, el límite que decide no es el del intervalo con todos (regla del 27 de diciembre)
    quieto = {'intervalo': (0.1, 0.5), 'sorteos_quietos': 7, 'sin_quietos': (-0.2, 0.5), 'limite_inferior': -0.2}
    with _pocos_giros(), _con(v3, intervalo_diferencia=lambda *a: quieto), tempfile.TemporaryDirectory() as t:
        r = v3.validar(_historia(UNO), lambda _: None, ruta=Path(t) / 'r.db')[0]
    assert r['cifras']['limite_inferior'] == -0.2 and r['cifras']['limite_superior'] == 0.5 and not r['condiciones']['intervalo']
    assert r['intervalo'] == quieto
    # La primera señal que se califica es la que se enciende en la primera hora de 2022
    tres = SimpleNamespace(senales=pd.DataFrame({'enciende': [9, 10, 11]}), empieza=10)
    assert m3.Historia.del_examen.fget(tres).tolist() == [False, True, True]


def test_la_cuenta_de_btc_y_eth_es_la_de_la_ronda_2():
    h = _historia(UNO)
    s = v2.Datos(h.mercado, h.puestos, None).senales(v2.COMPARACION)
    suyas = v3.senales_de_btc_y_eth(h)
    assert suyas.equals(s[s['enciende'] >= h.empieza].reset_index(drop=True)) and len(suyas) > 40
    examen, nota = h.senales[h.del_examen].reset_index(drop=True), np.arange(h.del_examen.sum(), dtype=float)
    donde = v3.notas_de(suyas, examen, nota).astype(int)                # cada una recibe la nota de su moneda y su hora
    assert (examen.loc[donde, ['moneda', 'enciende']].to_numpy() == suyas[['moneda', 'enciende']]).all().all()
    falta = np.delete(np.arange(len(examen)), donde[3])
    assert 'sin nota' in _debe_fallar(lambda: v3.notas_de(suyas, examen.loc[falta], nota[falta]))


def test_la_primera_etapa_se_detiene():
    # Sin veredicto y sin cifras: un cálculo que falla no es un resultado
    h, malos = _historia(UNO), []

    def validar(modulo, error: type[Exception], **cambios) -> str:
        with _pocos_giros(), _con(modulo, **cambios), tempfile.TemporaryDirectory() as t:
            mensaje = _debe_fallar(lambda: v3.validar(h, malos.append, ruta=Path(t) / 'r.db'), error)
        assert not re.search(r'\d[.,]\d', mensaje), mensaje
        return mensaje
    assert 'tres cálculos' in validar(v3, RuntimeError, conciliar_cartera=lambda m, r: {'coinciden': False})
    sin_limite = {'intervalo': (np.nan, 1.0), 'sorteos_quietos': 0, 'sin_quietos': None, 'limite_inferior': np.nan}
    assert 'limite_inferior' in validar(v3, RuntimeError, intervalo_diferencia=lambda *a: sin_limite)
    # Tampoco se entrega nada si lo indefinido es una cifra que solo se informa
    assert 'mejora_sin_tres_meses' in validar(v3, RuntimeError, mejora_sin_los_mejores=lambda *a: np.nan)
    # Un solo Sharpe que no existe, en un giro, en una variante o en un reparto
    normal = v3.sharpe_de_rendimientos
    for cual in (0, 5, 14, 22, 27, 30):
        veces = []

        def falla_una(x: np.ndarray) -> float:
            veces.append(1)
            return np.nan if len(veces) == cual + 1 else normal(x)
        assert 'no tiene Sharpe' in validar(v3, ValueError, sharpe_de_rendimientos=falla_una) and len(veces) == cual + 1
    # Y una cuenta a la que le sobra o le falta un día
    corta = v3.simular
    assert 'horas' in validar(v3, ValueError, simular=lambda *a, **k: (corta(*a, **k)[0][:-24],))
    assert set(malos) <= set(_validada().avisos)


def test_el_informe_en_palabras():
    r = json.loads(json.dumps(_validada().informe))
    texto = '\n'.join(v3.redactar(r))
    assert texto.count('  CUMPLE') + texto.count('  NO CUMPLE') == 7
    for cifras, no_cumple, decision, entra in (
            ({}, 0, 'mejora demostrada', True), ({'limite_inferior': -0.1}, 2, 'mejora sin demostrar', False),
            ({'giros_superados': 0.5, 'mejora_con_costos': -0.1}, 3, 'mejora sin demostrar', False),
            ({'sharpe_btc_eth': 0.9}, 1, 'mejora demostrada', False), ({'ganancia_con_costos': -5.0}, 1, 'mejora demostrada', False),
            ({'sharpe_con_notas': 0.4}, 2, 'no mejora', False),
            ({'parada_con_costos': '2024-02-29 05:00:00'}, 1, 'mejora demostrada', False)):
        c = r['cifras'] | CIFRAS | cifras
        segunda = v3.segunda_pregunta(c)
        otra = r | {'cifras': c, 'condiciones': v3.condiciones(c), 'segunda_pregunta': segunda, 'decision': v3.decidir(c),
                    'sigue_a_las_ocho_pruebas': all(segunda.values())}
        lineas = '\n'.join(v3.redactar(otra))
        assert lineas.count('  NO CUMPLE') == no_cumple and f'RESULTADO: {decision.upper()}\n' in lineas, cifras
        assert ('SIGUE A LAS OCHO PRUEBAS' in lineas) == entra and ('NO ENTRA' in lineas) != entra
        assert ('parada el 2024-02-29' in lineas) == ('parada_con_costos' in cifras)
    assert 'Mejoran 10 de 10' in lineas and 'Sharpe con notas 0,70, sin notas 0,50: diferencia +0,200' in lineas
    # Con pocas señales cerradas los aciertos no se pueden medir, y se dice
    vacia = r | {'cifras': r['cifras'] | {'tercios': None, 'aciertos_superados': None}}
    assert '\n'.join(v3.redactar(vacia)).count('no se pudo medir') == 2


def test_da_lo_mismo_que_el_ensayo():
    # El primer control, en pequeño: un mercado propio y uno con datos prestados. Completo son 280 (ensayo_ronda3.py)
    if not hasattr(cartera._recorrer, 'py_func'):
        print("          (sin numba no se compara con el ensayo)")
        return
    for tarea in (('se invierte', 80_001), ('otro mercado', 80_002)):
        r = e3.comparar(tarea)
        assert r['distintas'] == {} and r['comparadas'] == 23, r


def test_repite_lo_guardado():
    # El archivo de resultados salió de este programa. Sin numba tardaría demasiado, y no se comprueba
    if not hasattr(cartera._recorrer, 'py_func'):
        print("          (sin numba no se comprueba el archivo guardado)")
        return
    filas = json.loads((r3.CARPETA / 'exploracion_ronda3.json').read_text(encoding='utf-8'))
    for escenario in ('otro mercado', 'mucho'):
        guardada = next(f for f in filas if f['escenario'] == escenario)
        nueva = r3.ensayar(escenario, guardada['semilla'])
        assert nueva.keys() == guardada.keys()
        assert all(math.isclose(x, guardada[k], rel_tol=1e-6, abs_tol=1e-6) if isinstance(x, float) else x == guardada[k]
                   for k, x in nueva.items()), (guardada, nueva)
    semillas = {e: range(r3.PRIMERA_SEMILLA, r3.PRIMERA_SEMILLA + cuantos) for e, (*_, cuantos) in r3.ESCENARIOS.items()}
    assert [(f['escenario'], f['semilla']) for f in filas] == [(e, s) for e, x in semillas.items() for s in x]
    assert all(r3.decidir(f) == f['decision'] for f in filas)


# =============================================================================
# LOS DATOS DESCARGADOS
# =============================================================================

def test_cargar_la_historia_de_la_descarga():
    # Un mercado inventado, guardado como lo hace descarga_ronda2.py: el volumen queda con menos decimales (float32)
    monedas = [x for nombre, v in _velas(UNO).items() for x in separar_monedas(nombre, v, FIN)]
    usadas = {_historia(UNO).mercado.monedas[k] for k in np.unique(_historia(UNO).puestos[3:])} | {'BTC', 'ETH'}
    monedas = [Moneda(x.nombre, x.velas.assign(compra_usdt=0.0), x.muere) for x in monedas if x.nombre in usadas]
    listas = listas_mensuales(resumir_por_dia(monedas), pd.date_range('2020-01-01', FIN, freq='MS'), 36)
    with tempfile.TemporaryDirectory() as t:
        carpeta, ronda2 = Path(t), Path(t) / 'ronda2'
        ronda2.mkdir()
        guardar_monedas(monedas, ronda2)
        grandes = pd.concat([x.velas.loc['2020-01-01':].assign(ticker=x.nombre, volume=1.0, delta=0.0)
                             for x in monedas if x.nombre in ('BTC', 'ETH')])

        def sellar(cuales: pd.DataFrame = listas, codigo: str = descarga_ronda2.version_datos(),
                   velas: pd.DataFrame = grandes) -> tuple:
            """Deja la carpeta lista. Devuelve las huellas que espera cargar_historia."""
            cuales.to_csv(ronda2 / 'listas.csv', index=False)
            velas.to_parquet(carpeta / 'velas_1h_diseno.parquet')
            (ronda2 / 'origen.json').write_text(json.dumps({'codigo': codigo}), encoding='utf-8')
            ronda1 = agregar_indicadores(cargar_velas_diseno(carpeta))
            return carpeta, descarga_ronda2.huellas_de_archivos(ronda2), v2.huella_datos(ronda1, ronda1.assign(senal=0))['huella']
        h, directa = v3.cargar_historia(*sellar()), m3.armar_historia(monedas, listas)
        assert h.senales.equals(directa.senales) and h.mercado.huellas == directa.mercado.huellas and h.puestos.shape == (74, 30)
        assert h.volumen.dtype == np.float64 and np.array_equal(h.volumen, directa.volumen.astype('float32').astype('float64'))
        # Por eso el dato del volumen cambia en la octava cifra, y ninguna nota se mueve
        una, otra = (m3.calificar(x, m3.siete_datos(x))[0] for x in (h, directa))
        assert np.allclose(una, otra, atol=1e-9, equal_nan=True)
        # Se niega si los datos no son los revisados, si los armó otro código, o si las velas de la ronda 1 son otras
        completa = sellar()
        with _con(v3, armar_historia=lambda *_: replace(h, puestos=h.puestos[:, :29])):          # todos los meses con 29
            assert '30 monedas' in _debe_fallar(lambda: v3.cargar_historia(*completa))
        for cambio in ({'codigo': 'otro'}, {'cuales': listas.assign(volumen_mediano=1.0)},
                       {'velas': grandes.assign(low=grandes['low'] * 0.999)}):
            sellar(**cambio)
            _debe_fallar(lambda: v3.cargar_historia(*completa))
        assert 'no son las mismas' in _debe_fallar(lambda: v3.cargar_historia(
            *sellar(velas=grandes.assign(close=np.where(grandes['ticker'] == 'ETH', grandes['close'] * 1.0001, grandes['close'])))))
        # Si no se le dice otra cosa, solo acepta los de verdad
        assert all(n in _debe_fallar(lambda: v3.cargar_historia(carpeta)) for n in v2.DATOS_REVISADOS)
        assert v3.cargar_historia.__defaults__ == (v3.CARPETA_DATOS, v2.DATOS_REVISADOS, v2.RONDA1_REVISADA)
        # Un mes con 29 monedas, o una sola vela del examen final, bastan para detenerse
        corta = listas[~((listas['mes'] == '2021-07-01') & (listas['puesto'] == 30))]
        assert '30 monedas' in _debe_fallar(lambda: v3.cargar_historia(*sellar(corta)))
        una = next(x for x in monedas if x.nombre not in ('BTC', 'ETH') and x.velas.index[-1] == FIN)
        larga = pd.concat([una.velas, una.velas.iloc[-1:].set_axis(pd.DatetimeIndex([FIN + HORA], name='timestamp'))])
        guardar_monedas([*(x for x in monedas if x is not una), Moneda(una.nombre, larga, None)], ronda2)
        assert 'examen' in _debe_fallar(lambda: v3.cargar_historia(*sellar()))


# =============================================================================
# LA ÚNICA CORRIDA
# =============================================================================

SECRETO = 'una cifra que nadie debe ver todavía'
ARCHIVOS = ['ronda3.json', 'ronda3.txt', 'ronda3_curva.csv', 'ronda3_diarios.csv', 'ronda3_meses.csv', 'ronda3_senales.csv']


def _validacion_de_mentira(historia, avisar, *, ruta: Path) -> tuple[dict, dict[str, pd.DataFrame]]:
    for k in range(correr_ronda3.PASOS):
        avisar(f'paso {k}')
    t2._anotar_de_mentira(ruta, 12, v3.ESTRATEGIA)
    tabla = pd.DataFrame({'sin notas': [1.0, 2.0]}, index=pd.DatetimeIndex(['2022-01-01', '2022-01-02']))
    return {'secreto': SECRETO, 'huellas': {}, 'variantes_en_el_registro': contar_intentos(ruta)}, dict.fromkeys(
        ('curva', 'diarios', 'senales', 'meses'), tabla)


@contextlib.contextmanager
def _corrida(validar=_validacion_de_mentira, cargar=lambda: None, variantes: int = 27, ronda2: bool = True,
             pendientes: tuple[str, ...] = ()) -> Iterator[tuple]:
    """correr_ronda3.py con datos, cuentas y registro de mentira.

    Da la carpeta de resultados, el registro, cómo correrlo y lo que muestra.
    """
    antes = sys.argv
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()) as pantalla:
        carpeta, ruta = Path(t) / 'resultados', Path(t) / 'registro.db'
        if variantes:
            t2._anotar_de_mentira(ruta, variantes, 'anteriores')
            with contextlib.closing(sqlite3.connect(ruta)) as con, con:
                con.execute(correr_ronda3._TABLA_CORRIDAS)
                con.execute("INSERT INTO corridas (nombre, empezo, version, archivos) VALUES ('ronda2', 'ayer', 'x', ?)",
                            ('{}' if ronda2 else None,))

        def correr(*opciones: str) -> int:
            sys.argv = ['correr_ronda3.py', *(opciones or ['--con-datos-reales'])]
            return correr_ronda3.main()
        try:
            with _con(correr_ronda3, CARPETA_RESULTADOS=carpeta, RUTA_REGISTRO=ruta, cargar_historia=cargar, validar=validar,
                      redactar=lambda r: [r['secreto']], controles_pendientes=lambda carpeta: list(pendientes)):
                yield carpeta, ruta, correr, pantalla
        finally:
            sys.argv = antes


def test_la_primera_etapa_se_corre_una_sola_vez():
    cargas = []
    with _corrida(cargar=lambda: cargas.append(1)) as (carpeta, ruta, correr, pantalla):
        # Hay que pedirlo con todas sus letras, y no hay ninguna opción para repetir
        sys.argv = ['correr_ronda3.py']
        assert correr_ronda3.main() == 1
        for opciones in (['--con-datos'], ['--con-datos-reales', '--repetir']):
            with contextlib.redirect_stderr(io.StringIO()):
                _debe_fallar(lambda x=opciones: correr(*x), SystemExit)
        assert not cargas and t2._hay(carpeta) == [] and correr_ronda3.corrida_guardada(ruta) is None

        assert correr() == 0 and t2._hay(carpeta) == ARCHIVOS and pantalla.getvalue().count(SECRETO) == 1
        texto = (carpeta / 'ronda3.txt').read_text(encoding='utf-8')
        assert pantalla.getvalue().endswith(texto) and 'no terminaron: 0.' in texto
        informe = json.loads((carpeta / 'ronda3.json').read_text(encoding='utf-8'))
        assert informe['huellas']['programa'] == v2.version_completa(correr_ronda3.correr_una_vez)
        assert informe['corridas_cortadas'] == []
        # Los experimentos pasaron al registro y los anteriores siguen iguales. La corrida de la ronda 2 sigue ahí
        assert leer_registro(ruta)['estrategia'].tolist() == ['anteriores'] * 27 + [v3.ESTRATEGIA] * 12
        guardados = {n: (carpeta / n).read_bytes() for n in ARCHIVOS}
        fecha, archivos = correr_ronda3.corrida_guardada(ruta)
        assert fecha in texto and {n: x.encode('utf-8') for n, x in archivos.items()} == guardados
        assert correr_ronda3.corrida_guardada(ruta, 'ronda2') == ('ayer', {}) and t2._corridas(ruta) == [True, True]

        # Nunca más, aunque se pierdan los archivos: vuelven a quedar como estaban
        completo = ruta.read_bytes()
        assert correr() == 1 and f'ya se corrió el {fecha}, y no se repite' in pantalla.getvalue()
        for quedan in (ARCHIVOS[1:], []):
            for n in ARCHIVOS:
                (carpeta / n).unlink(missing_ok=True)
            for n in quedan:
                (carpeta / n).write_text('otra cosa', encoding='utf-8')
            assert correr() == 1 and {n: (carpeta / n).read_bytes() for n in t2._hay(carpeta)} == guardados
        assert cargas == [1] and ruta.read_bytes() == completo

    # Con otro registro en su lugar, basta con un archivo de esta ronda, o con un experimento, para negarse
    with _corrida(cargar=lambda: cargas.append(1)) as (carpeta, ruta, correr, pantalla):
        carpeta.mkdir()
        (carpeta / 'ronda3_vieja.txt').write_text('algo', encoding='utf-8')
        assert correr() == 1 and 'Señales: ronda3_vieja.txt' in pantalla.getvalue()
        (carpeta / 'ronda3_vieja.txt').unlink()
        t2._anotar_de_mentira(ruta, 1, v3.ESTRATEGIA)
        assert correr() == 1 and 'Señales: experimentos de esta ronda' in pantalla.getvalue() and cargas == [1]


def test_la_corrida_pide_los_controles_y_el_registro_del_proyecto():
    cargas = []
    for que, mensaje in (({'pendientes': ('el segundo control no pasó',)}, 'el segundo control no pasó'),
                         ({'variantes': 0}, 'Falta'),
                         ({'variantes': 26}, 'tiene 26 variantes'), ({'variantes': 28}, 'tiene 28 variantes'),
                         ({'ronda2': False}, 'con el resultado de esa ronda guardado')):
        with _corrida(cargar=lambda: cargas.append(1), **que) as (carpeta, ruta, correr, pantalla):
            assert correr() == 1 and mensaje in pantalla.getvalue() and t2._hay(carpeta) == [] and not cargas, que
            assert not ruta.exists() or correr_ronda3.corrida_guardada(ruta) is None

    # Si al final no son 39 variantes, no se guarda nada
    def otra_cuenta(historia, avisar, *, ruta: Path) -> tuple:
        informe, tablas = _validacion_de_mentira(historia, avisar, ruta=ruta)
        return informe | {'variantes_en_el_registro': 40}, tablas
    with _corrida(otra_cuenta) as (carpeta, ruta, correr, pantalla):
        assert '40 variantes' in _debe_fallar(correr, RuntimeError)
        assert contar_intentos(ruta) == 27 and t2._hay(carpeta) == [] and SECRETO not in pantalla.getvalue()


def test_no_se_ve_nada_de_la_primera_etapa_hasta_guardarla():
    def cortada(error: type[BaseException]):
        def validar(historia, avisar, *, ruta: Path) -> None:
            _validacion_de_mentira(historia, avisar, ruta=ruta)
            raise error('se cortó')
        return validar

    def indefinida(historia, avisar, *, ruta: Path) -> tuple:
        informe, tablas = _validacion_de_mentira(historia, avisar, ruta=ruta)
        return informe | {'x': math.nan}, tablas

    def sin_datos() -> None:
        raise ValueError('hay un mes sin 30 monedas en su lista')
    for falla, error in (({'cargar_historia': sin_datos}, ValueError), ({'validar': cortada(ValueError)}, ValueError),
                         ({'validar': cortada(KeyboardInterrupt)}, KeyboardInterrupt), ({'validar': indefinida}, ValueError)):
        with _corrida() as (carpeta, ruta, correr, pantalla):
            antes = leer_registro(ruta)
            with _con(correr_ronda3, **falla):
                _debe_fallar(correr, error)
            assert t2._hay(carpeta) == [] and leer_registro(ruta).equals(antes) and SECRETO not in pantalla.getvalue(), falla
            assert 'No quedó guardado ni se mostró ningún resultado' in pantalla.getvalue()
            cortadas = 0 if 'cargar_historia' in falla else 1           # queda anotado que empezó, si alcanzó a tener los datos
            assert t2._corridas(ruta) == [True, *[False] * cortadas]
            assert correr() == 0 and t2._hay(carpeta) == ARCHIVOS and f'no terminaron: {cortadas}.' in pantalla.getvalue()
            informe = json.loads((carpeta / 'ronda3.json').read_text(encoding='utf-8'))
            assert [sorted(x) for x in informe['corridas_cortadas']] == [['empezo', 'version']] * cortadas

    # Si se corta justo después de guardar, no se pierde ni se repite
    with _corrida() as (carpeta, ruta, correr, pantalla):
        def corta(*_) -> None:
            raise KeyboardInterrupt
        with _con(correr_ronda3, _escribir=corta):
            _debe_fallar(correr, KeyboardInterrupt)
        assert 'el resultado quedó guardado' in pantalla.getvalue().splitlines()[-1] and t2._hay(carpeta) == []
        assert correr() == 1 and t2._hay(carpeta) == ARCHIVOS and contar_intentos(ruta) == 39

    # Mientras calcula solo dice por cuál paso va
    vistos = []

    def mirar(historia, avisar, *, ruta: Path) -> tuple:
        salida = _validacion_de_mentira(historia, avisar, ruta=ruta)
        vistos.append(sys.stdout.getvalue())
        return salida
    with _corrida(mirar) as (carpeta, ruta, correr, pantalla):
        assert correr() == 0 and '  7 de 7: paso 6' in vistos[0] and SECRETO not in vistos[0]


def test_dos_corridas_de_la_ronda_3_a_la_vez():
    calculos = []

    def validar(historia, avisar, *, ruta: Path) -> tuple:
        calculos.append(1)
        return _validacion_de_mentira(historia, avisar, ruta=ruta)

    def otra_mientras_tanto() -> None:
        hechos = len(calculos)
        assert correr() == 1 and 'otra corrida en marcha' in pantalla.getvalue() and len(calculos) == hechos

    def y_al_calcular(historia, avisar, *, ruta: Path) -> tuple:
        salida = validar(historia, avisar, ruta=ruta)
        otra_mientras_tanto()
        return salida
    with _corrida(y_al_calcular, otra_mientras_tanto) as (carpeta, ruta, correr, pantalla):
        assert correr() == 0 and calculos == [1] and t2._corridas(ruta) == [True, True]
    # Aunque la otra corra completa justo entre las dos veces que esta aparta el registro
    calculos.clear()
    apartar, veces = correr_ronda3._apartar, []

    def con_intrusa(registro: sqlite3.Connection, ruta: Path) -> None:
        veces.append(1)
        if len(veces) == 2:
            assert correr() == 0
        apartar(registro, ruta)
    with _corrida(validar) as (carpeta, ruta, correr, pantalla), _con(correr_ronda3, _apartar=con_intrusa):
        assert correr() == 1 and calculos == [1] and t2._corridas(ruta) == [True, False, True]
    # Y con dos hilos que arrancan juntos
    calculos.clear()
    with _corrida(validar, lambda: time.sleep(0.3)) as (carpeta, ruta, correr, pantalla):
        juntas, salidas = threading.Barrier(2), []
        hilos = [threading.Thread(target=lambda: (juntas.wait(10), salidas.append(correr()))) for _ in range(2)]
        for x in hilos:
            x.start()
        for x in hilos:
            x.join()
        assert sorted(salidas) == [0, 1] and calculos == [1] and contar_intentos(ruta) == 39


def test_la_corrida_completa_de_la_ronda_3_en_pequeno():
    # El programa de verdad, con la validación de verdad y una copia del registro del proyecto, en un mercado inventado
    if v2.ya_validada(AQUI / 'registro.db', v3.ESTRATEGIA):             # ya se corrió con los datos reales
        return
    x = _validada()
    with _pocos_giros(), _corrida(v3.validar, lambda: _historia(UNO), variantes=0) as (carpeta, ruta, correr, pantalla), \
            _con(correr_ronda3, redactar=v3.redactar):
        shutil.copy(AQUI / 'registro.db', ruta)
        assert correr() == 0 and contar_intentos(ruta) == 39 and len(leer_registro(ruta)) == 43 + 16
        r = json.loads((carpeta / 'ronda3.json').read_text(encoding='utf-8'))
        assert r.pop('corridas_cortadas') == [] and r['huellas'].pop('programa').startswith('correr_una_vez@')
        assert r == json.loads(json.dumps(x.informe | {'variantes_en_el_registro': 39}))
        assert '\n'.join(v3.redactar(x.informe)) in pantalla.getvalue() and v2.ya_validada(ruta, v3.ESTRATEGIA)
        for nombre, tabla in x.tablas.items():                          # los archivos guardan cada número con todas sus cifras
            indice = {'index_col': 0, 'parse_dates': True} if nombre in ('curva', 'diarios') else {}
            leida = pd.read_csv(carpeta / f'ronda3_{nombre}.csv', float_precision='round_trip', **indice)
            assert list(leida) == list(tabla) and len(leida) == len(tabla), nombre
            for columna in tabla.select_dtypes('number'):
                assert np.array_equal(leida[columna].astype(float), tabla[columna].astype(float), equal_nan=True), (nombre, columna)
        assert correr() == 1


# =============================================================================
# LOS DOS CONTROLES
# =============================================================================

def test_los_mercados_de_los_controles_son_los_de_las_reglas():
    iguales, reservados = e3.tareas_iguales(), e3.tareas_reservadas()
    assert len(iguales) == len(set(iguales)) == 280 and {e for e, _ in iguales} == set(r3.ESCENARIOS)
    assert {s for _, s in iguales} == set(range(80_000, 80_040))
    assert len(reservados) == len(set(reservados)) == 800 and {s for _, s in reservados} == set(range(90_000, 90_400))
    assert {e for e, _ in reservados} == {'sin tendencias', 'otro mercado'} and r3.ESCENARIOS['otro mercado'][3] == 'al azar'
    # 29 pasan y 30 no, en cualquiera de los dos grupos
    for a, b, pasa in ((29, 29, True), (30, 0, False), (0, 30, False)):
        filas = [{'escenario': e, 'decision': 'mejora demostrada' if k < n else 'no mejora', 'sigue_a_las_ocho_pruebas': k < 3}
                 for e, n in (('sin tendencias', a), ('otro mercado', b)) for k in range(400)]
        r = e3.resumir_reservados(filas)
        assert r['pasa'] == pasa and r['sin tendencias']['mejora demostrada'] == a and r['otro mercado']['mercados'] == 400
        assert r['otro mercado']['no mejora'] == 400 - b and r['sin tendencias']['seguirian_a_las_ocho_pruebas'] == 3


def test_el_primer_control_compara_de_verdad():
    mia = {'a': 1.0, 'b': 3, 'c': 'no mejora', 'd': None, 'e': False}
    assert e3.distintas(mia, mia | {'a': 1 + 1e-12, 'dato_bajo': 4.0, 'semilla': 1}) == {}
    for otra in ({'a': 1 + 1e-8}, {'b': 4}, {'c': 'mejora demostrada'}, {'d': 0.0}, {'e': True}, {'e': 0}, {'f': 1}, {'a': 1}):
        assert list(e3.distintas(mia, mia | otra)) == list(otra), otra
    assert e3.distintas(mia, {k: x for k, x in mia.items() if k != 'b'}) == {'b': [3, None]}
    # Compara todo lo que calculó el ensayo, menos lo que ese programa mide por su cuenta
    guardada = json.loads((r3.CARPETA / 'exploracion_ronda3.json').read_text(encoding='utf-8'))[0]
    assert guardada.keys() - e3.con_sus_nombres(_validada().informe).keys() == e3.SOLO_DEL_ENSAYO
    dos = [{'escenario': 'x', 'semilla': 1, 'distintas': {}}, {'escenario': 'x', 'semilla': 2, 'distintas': {'a': 1}}]
    assert e3.resumir_iguales(dos) == {'mercados': 2, 'iguales': 1, 'distintos': [['x', 2]], 'pasa': False}


def test_los_controles_se_reanudan_y_no_se_borran():
    hechos, tareas = [], [('sin tendencias', 1), ('otro mercado', 1), ('sin tendencias', 2), ('otro mercado', 2)]

    def medir(tarea: tuple[str, int]) -> dict:
        hechos.append(tarea)
        return {'escenario': tarea[0], 'semilla': tarea[1], 'decision': 'no mejora', 'sigue_a_las_ocho_pruebas': False}

    def correr(ruta: Path, cuales: list[tuple[str, int]] = tareas) -> dict:
        hechos.clear()
        e3._correr(medir, cuales, e3.resumir_reservados, ruta)
        return json.loads(ruta.read_text(encoding='utf-8'))
    version, controles = v2.version_completa(e3.ensayar), e3.controles_pendientes
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()), _con(e3, ProcessPoolExecutor=t2._DeAUno):
        carpeta = Path(t)
        ruta = carpeta / e3.ARCHIVO_RESERVADOS
        assert ['no se ha corrido' in x for x in controles(carpeta)] == [True, True]
        r = correr(ruta, tareas[:3])
        assert hechos == tareas[:3] and r['version'] == version and r['completo'] and len(r['mercados']) == 3
        # Sigue donde iba, y el archivo queda igual que si se corriera de una vez
        assert len(correr(ruta)['mercados']) == 4 and hechos == tareas[3:]
        de_una_vez = carpeta / 'x.json'
        correr(de_una_vez)
        assert de_una_vez.read_bytes() == ruta.read_bytes() and correr(ruta) and hechos == []
        # Si no son los mercados que tocan, los corre todos
        assert len(correr(ruta, tareas[1:])['mercados']) == 3 and hechos == tareas[1:]
        # Cortado a la mitad: lo que ya estaba sigue entero, y no cuenta como terminado
        def se_corta(tarea: tuple[str, int]) -> dict:
            if tarea == tareas[2]:
                raise KeyboardInterrupt
            return medir(tarea)
        ruta.unlink()
        _debe_fallar(lambda: e3._correr(se_corta, tareas, e3.resumir_reservados, ruta), KeyboardInterrupt)
        r = json.loads(ruta.read_text(encoding='utf-8'))
        assert len(r['mercados']) == 2 and not r['completo'] and 'no terminó' in controles(carpeta)[1]
        assert correr(ruta)['completo'] and hechos == tareas[2:] and len(controles(carpeta)) == 1
        # El primero también cuenta, y ninguno sirve si no pasó
        shutil.copy(ruta, carpeta / e3.ARCHIVO_IGUAL)
        assert controles(carpeta) == []
        for archivo, cual in ((e3.ARCHIVO_IGUAL, 'primer'), (e3.ARCHIVO_RESERVADOS, 'segundo')):
            bueno = (carpeta / archivo).read_text(encoding='utf-8')
            (carpeta / archivo).write_text(bueno.replace('"pasa": true', '"pasa": false'), encoding='utf-8')
            assert controles(carpeta) == [f'el {cual} control ({"--igual" if cual == "primer" else "--reservados"}) no pasó']
            (carpeta / archivo).write_text(bueno, encoding='utf-8')
        # Con otra versión del código, la corrida anterior de los reservados no se borra: la nueva queda al lado
        donde = e3._archivo_de_reservados
        with _con(e3, version_completa=lambda f: 'nueva'):
            assert donde(carpeta, 'nueva').name == 'ensayo_ronda3_reservados_2.json' and len(controles(carpeta)) == 2
            correr(donde(carpeta, 'nueva'))
            assert hechos == tareas and donde(carpeta, 'nueva').name == 'ensayo_ronda3_reservados_2.json'
            assert len(controles(carpeta)) == 1 and donde(carpeta, 'otra').name == 'ensayo_ronda3_reservados_3.json'
            # Si el archivo es uno solo, como el del primer control, empieza otra vez desde cero
            assert correr(de_una_vez)['version'] == 'nueva' and hechos == tareas
        assert donde(carpeta, version) == ruta and controles(carpeta) == []


def test_los_reservados_no_se_tocan_sin_el_primer_control():
    antes, hechos = sys.argv, []
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()) as pantalla:
        with _con(e3, CARPETA_RESULTADOS=Path(t), _correr=lambda *a: hechos.append(a[0].__name__) or {'pasa': True}):
            try:
                for opcion, sale in (('--reservados', 1), ('--igual', 0), ('--otra', 1)):
                    sys.argv = ['ensayo_ronda3.py', opcion]
                    assert e3.main() == sale, opcion
                assert hechos == ['comparar'] and 'no se tocan todavía' in pantalla.getvalue()
                (Path(t) / e3.ARCHIVO_IGUAL).write_text(json.dumps(
                    {'version': v2.version_completa(e3.ensayar), 'completo': True, 'resumen': {'pasa': True}}), encoding='utf-8')
                sys.argv = ['ensayo_ronda3.py', '--reservados']
                assert e3.main() == 0 and hechos == ['comparar', 'medir_reservado']
            finally:
                sys.argv = antes


def test_la_version_cubre_el_programa_de_la_ronda_3():
    for modulo, funcion in (('validacion_ronda3', v3.validar), ('ensayo_ronda3', e3.ensayar),
                            ('correr_ronda3', correr_ronda3.correr_una_vez)):
        t2.exigir_version_completa(modulo, funcion, {'modelo_ronda3.py', 'validacion_ronda3.py'})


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
