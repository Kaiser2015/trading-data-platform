"""
tests_ronda3.py — Verificación de lo que se programa para la ronda 3.

Por ahora solo hay un programa, exploracion_ronda3.py, con el que se ensayan las
reglas propuestas. Todo se prueba con mercados inventados: no usa internet ni
datos reales, ni escribe en registro.db.

Los siete datos se comparan con una segunda versión escrita aparte
(_datos_a_mano), que sale de las velas y sigue solo la sección «Las cuentas, con
detalle» de docs/HIPOTESIS_RONDA3.md.

Ejecutar:  python tests_ronda3.py      (con numba, cerca de un minuto; sin él, varios)
"""
from __future__ import annotations

import functools
import json
import math
import sys
import time
import warnings
from types import SimpleNamespace

import numpy as np
import pandas as pd

import exploracion_ronda3 as r3
from cartera import CostosCartera, RiesgoCartera, simular
from monedas import HORA, separar_monedas
from validacion_ronda2 import FIN, INICIO, intervalo_diferencia, sortear_meses

DIA = pd.Timedelta(days=1)
UNO, OTRO = 3, 2                # semillas. En el 3 hay 24 de 30 señales encendidas al empezar 2020


# =============================================================================
# MERCADOS DE PRUEBA (solo lectura)
# =============================================================================

@functools.lru_cache(maxsize=None)
def _velas(semilla: int) -> dict[str, pd.DataFrame]:
    return r3.inventar(semilla, 0.027, 1.0)[0]


@functools.lru_cache(maxsize=None)
def _caso(semilla: int) -> r3.Caso:
    return r3.preparar(_velas(semilla))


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


def _debe_fallar(f, error: type = ValueError) -> None:
    try:
        with np.errstate(all='ignore'):
            f()
    except error:
        return
    raise AssertionError("debió detenerse")


def _propios(c: r3.Caso, **cambio) -> np.ndarray:
    return r3.siete_datos(c, c.senales['moneda'].to_numpy(), c.enciende, **r3.PRINCIPAL | cambio)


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
    c = _caso(UNO)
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
        datos = _propios(c, **numeros)
        for i in np.r_[primeras, a_la_vez, otras] if not numeros else np.r_[a_la_vez, otras[:12]]:
            lista = [c.m.monedas[k] for k in c.puestos[c.meses[c.enciende[i]]]]
            moneda = c.m.monedas[c.senales['moneda'][i]]
            a_mano = _datos_a_mano(monedas, prendidas, rangos[moneda], lista, ops, moneda, enciende[i], **n)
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


def test_el_modelo_es_el_de_las_reglas():
    # La misma suma de puntos por otro camino: mínimos cuadrados con siete filas más, que son el freno
    datos, resultado, venta, enciende, bordes = _inventados()
    nota = r3.poner_notas(datos, resultado, venta, enciende, bordes, 4, freno=300, tope=5)
    assert (nota[enciende < bordes[4]] == 0.5).all()
    for i in (4, 5):
        aprende = venta < bordes[i]
        x, y = datos[aprende], np.clip(resultado[aprende], -2, 5)
        centro, ancho = x.mean(axis=0), np.sqrt(((x - x.mean(axis=0)) ** 2).mean(axis=0))
        z = np.clip((x - centro) / ancho, -3, 3)
        puntos = np.linalg.lstsq(np.vstack([z, math.sqrt(300) * np.eye(7)]), np.r_[y - y.mean(), np.zeros(7)], rcond=None)[0]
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

    def ultima(d: np.ndarray) -> float:
        return r3.poner_notas(d, resultado, venta, enciende, np.array([0, 100, 200]), 1, freno=300, tope=5)[-1]
    assert [ultima(datos * np.r_[1, escala, np.ones(5)]) for escala in (1, 1e-10, 1e10)] == [0.75] * 3


def test_un_dato_que_no_cambia_no_cuenta():
    # R3S-05: si fue siempre igual, no suma ni resta ese mes, tampoco si después cambia. Es como si no estuviera
    datos, resultado, venta, enciende, bordes = _inventados()
    este_mes = (enciende >= bordes[4]) & (enciende < bordes[5])

    def notas(d: np.ndarray) -> np.ndarray:
        return r3.poner_notas(d, resultado, venta, enciende, bordes, 4, freno=300, tope=5)[este_mes]
    quieto = np.where(enciende < bordes[4], 0.3, 1e6)                   # por el redondeo, su desviación sale 1e-15 y no cero
    datos[::50, 0] = 40                                                 # al limitarlos, la media de esa columna ya no es cero
    datos[:, 3] = quieto
    assert 0 < datos[venta < bordes[4]].std(axis=0)[3] < 1e-14 and este_mes.sum() > 20
    assert np.array_equal(notas(datos), notas(np.delete(datos, 3, axis=1)))
    assert (notas(np.tile(quieto[:, None], 7)) == 0.5).all()            # si no cambió ninguno, el modelo no tiene opinión


def test_notas_de_los_casos_raros():
    # R3R-08: empates, datos que faltan y pocos ejemplos
    datos, resultado, venta, enciende, bordes = _inventados()

    def notas(d=datos, r=resultado, v=venta) -> np.ndarray:
        return r3.poner_notas(d, r, v, enciende, bordes, 4, freno=300, tope=5)
    assert (notas(np.ones_like(datos)) == 0.5).all()                    # un modelo sin opinión pone 50 a todas
    falta = datos.copy()
    falta[::7, 2] = np.nan
    assert (notas(falta)[::7] == 0.5).all() and np.isfinite(notas(falta)).all()
    otro = np.where(np.arange(len(datos)) % 7 == 0, 1e6, resultado)     # y tampoco enseñan
    assert np.array_equal(notas(falta), notas(falta, otro))
    _debe_fallar(lambda: notas(v=np.where(np.arange(len(venta)) < r3.MINIMO_PARA_APRENDER - 1, venta, -1)))
    for malo in (np.nan, np.inf):                                       # una operación cerrada siempre tiene resultado
        _debe_fallar(lambda x=malo: notas(r=np.r_[x, resultado[1:]]))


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
    quieta = np.full(len(r3.EXAMEN), 20_000.0)
    assert r3.sharpe(r3.diarios(quieta, r3.EXAMEN)) == 0
    assert r3.sharpe(r3.diarios(np.r_[quieta[:-1], 20_000.000000000004], r3.EXAMEN)) == 0
    _debe_fallar(lambda: r3.sharpe(np.full(1430, 0.001)))               # se movió, pero sin variar
    x = np.random.default_rng(0).normal(0.001, 0.01, 1430)
    assert np.allclose(r3.diarios(_capital(x), r3.EXAMEN), x, atol=1e-12)
    assert math.isclose(r3.sharpe(x), x.mean() / x.std(ddof=1) * math.sqrt(365))


def test_una_cuenta_con_todas_sus_horas():
    # R3S-02: antes una cuenta sin un día entero pasaba, porque solo se miraba que las horas fueran múltiplo de 24
    horas, capital = r3.EXAMEN, _capital(np.where(np.arange(1430) % 2 == 0, -0.002, 0.001))
    assert len(horas) == 34_320 and len(r3.diarios(capital, horas)) == 1430
    al_reves = np.r_[1, 0, np.arange(2, len(horas))]
    for quedan in (slice(1, None), slice(24, None), slice(None, -24), np.r_[0, np.arange(len(horas) - 1)], al_reves):
        _debe_fallar(lambda x=quedan: r3.diarios(capital[x], horas[x]))
    _debe_fallar(lambda: r3.diarios(capital[:-24], horas))
    _debe_fallar(lambda: r3.diarios(capital, horas + pd.Timedelta(days=1)))
    for malo in (np.nan, np.inf):
        _debe_fallar(lambda x=malo: r3.diarios(np.r_[capital[:100], x, capital[101:]], horas))


# =============================================================================
# LAS COMPARACIONES Y LA DECISIÓN
# =============================================================================

def test_giros_y_cambios():
    # Con 100 señales, los giros van de 5 a 95 lugares
    assert list(r3.distancias(100)) == list(range(5, 96)) and list(r3.distancias(7)) == [1, 2, 3, 4, 5, 6]
    nota, hora = np.array([0.2, 0.4, 0.9, 0.5, 0.7, 0.3]), np.array([10, 10, 12, 15, 15, 15])
    # Girar por hora: la media de la hora 15, 0,5, pasa a la 10. Cada señal conserva su diferencia con la de su hora
    girada = next(r3.girar_por_hora(nota, hora))
    assert np.allclose(girada, [0.4, 0.6, 0.3, 0.9, 1.0, 0.7])          # 0,9 + 0,2 no cabe: queda en 1
    # Cambiar en la hora: cada hora conserva sus notas, y la señal que está sola no cambia
    vistas = {tuple(x) for x in r3.cambiar_en_la_hora(nota, hora)}
    assert len(vistas) == 12 and all(sorted(x[:2]) == [0.2, 0.4] and x[2] == 0.9 and sorted(x[3:]) == [0.3, 0.5, 0.7]
                                     for x in vistas)


def test_tercios():
    # Tres tercios de dos señales. La última no se cerró, y no cuenta
    nota, resultado = np.array([0.1, 0.9, 0.5, 0.2, 0.8, 0.6, 0.99]), np.array([-1, 4, 0, -1, 2, 1, np.nan])
    assert r3.tercios(nota, resultado) == [-1, 0.5, 3] and r3.aciertos_superados(nota, resultado) == 1
    al_reves = np.array([0.9, 0.1, 0.5, 0.8, 0.2, 0.4]), np.array([-1, 4, 0, -1, 2, 1])
    assert r3.tercios(*al_reves) == [3, 0.5, -1] and r3.aciertos_superados(*al_reves) == 0
    # B30: con la misma nota, el orden de llegada no puede inventar una diferencia. Y un empate se reparte entre dos tercios
    resultado = np.array([-1.0, -1, 0, 0, 5, 5])
    assert np.allclose(r3.tercios(np.full(6, 0.5), resultado), 4 / 3)
    assert r3.tercios(np.array([0.1, 0.5, 0.5, 0.5, 0.5, 0.9]), resultado) == [0, 1, 3]
    # B42: en los giros cada señal conserva su propia ganancia. Promediando las empatadas daría 1
    assert r3.aciertos_superados(np.array([10.0, 50, 50, 50, 50, 90]), np.array([0.0, 5, 3, 1, 4, 2])) == 0.4
    # B31: con menos de tres señales cerradas no se puede medir
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        for cerradas in (0, 2):
            pocas = np.where(np.arange(5) < cerradas, 1.0, np.nan)
            assert r3.tercios(np.arange(5.0), pocas) == [None] * 3 and r3.aciertos_superados(np.arange(5.0), pocas) is None


def test_sin_los_mejores_meses():
    # La mejora de tres días en tres meses (ChatGPT, 7.3): sin esos meses las dos cuentas son iguales
    base = np.where(np.arange(1430) % 2 == 0, -0.002, 0.002)
    dias, nueva = r3.EXAMEN[::24], base.copy()
    nueva[dias.isin(pd.to_datetime(['2022-01-15', '2023-05-15', '2024-09-15']))] += 0.01
    assert r3.sharpe(nueva) - r3.sharpe(base) > 0.19 and r3.sin_los_mejores_meses(nueva, base) == 0
    limite = intervalo_diferencia(nueva, base, dias, sortear_meses(47))['limite_inferior']
    assert limite > 0.06                                                # y aun así el intervalo queda por encima de cero
    nueva[dias == '2025-02-10'] += 0.004                                # un cuarto mes, con menos ventaja, sí se queda
    quedan = ~dias.strftime('%Y-%m').isin(['2022-01', '2023-05', '2024-09'])
    assert math.isclose(r3.sin_los_mejores_meses(nueva, base), r3.sharpe(nueva[quedan]) - r3.sharpe(base[quedan]))
    assert r3.sin_los_mejores_meses(nueva, base) > 0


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


def test_repite_lo_guardado():
    # El archivo de resultados salió de este programa. Sin numba tardaría demasiado, y no se comprueba
    if not hasattr(r3._MOTOR, 'py_func'):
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
