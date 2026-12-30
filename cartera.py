"""
cartera.py — Módulo 15: una sola cuenta para muchas monedas.

Es el motor desde la ronda 2. Las reglas están aprobadas en
docs/HIPOTESIS_RONDA2.md. Cada hora, en este orden:

  1. En la apertura vende lo que perdió la señal en la vela anterior.
  2. En la apertura compra las señales nuevas, hasta donde alcance el riesgo.
  3. Durante la hora vende lo que toque su stop.
  4. Al cierre da por perdido lo que esté en una moneda que murió.
  5. Al cierre valora la cuenta y revisa la caída máxima.

El motor no recibe una columna de señal por moneda, como el de la ronda 1, sino
una tabla con una fila por señal: en qué moneda, cuándo se enciende y cuándo se
apaga. Así la prueba contra el azar puede mover todo el calendario y dejar dos
señales en la misma moneda, que cuentan como dos posiciones.

La tabla puede traer una columna `peso`: cuántas veces lo normal arriesga cada
señal. La ronda 3 la usa para arriesgar más en las que un modelo califica mejor.
Sin esa columna, todas arriesgan lo normal.

Con `pip install numba` el motor se compila y corre unas 100 veces más rápido.
Sin numba funciona igual y da los mismos resultados.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from estrategias import tendencia
from modelos import Portafolio
from monedas import GRANDES, HORA, Moneda
from registro import (RUTA_REGISTRO, _TABLA, _huella_archivos, _iguales, _json, _metricas_a_dict, _normalizar,
                      version_senal)
from riesgo import MARGEN

try:
    from numba import njit as _njit
    compilar = _njit(cache=True)
except ImportError:
    def compilar(funcion: Callable) -> Callable:
        return funcion

CAPITAL_CARTERA = 20_000.0          # USDT simulados, una sola cuenta
CODIGO_CARTERA = ['cartera.py', 'riesgo.py']

# Cómo termina cada señal. Las cinco primeras se compraron; las otras seis, no:
# no quedaba riesgo ni efectivo, nunca se pudo operar a tiempo, no se podía poner
# un stop válido, la cuenta ya estaba detenida, venía encendida desde antes de que
# empezara la cuenta, o su peso era cero.
FINALES = ['abierta', 'señal', 'stop', 'parada', 'perdida', 'sin espacio', 'sin operar', 'inválida', 'cuenta detenida',
           'anterior', 'peso cero']
(ABIERTA, SENAL, STOP, PARADA, PERDIDA, SIN_ESPACIO, SIN_OPERAR, INVALIDA, DETENIDA, ANTERIOR, PESO_CERO) = FINALES
# El motor compilado no maneja textos: usa la posición en FINALES
(_ABIERTA, _SENAL, _STOP, _PARADA, _PERDIDA, _SIN_ESPACIO, _SIN_OPERAR, _INVALIDA, _DETENIDA, _ANTERIOR,
 _PESO_CERO) = range(len(FINALES))


@dataclass(frozen=True)
class CostosCartera:
    """Costos por ejecución, como fracción (0.001 = 0,10 %). Ver costos.Costos."""
    comision: float = 0.0010
    deslizamiento_grandes: float = 0.0005       # BTC y ETH
    deslizamiento_otras: float = 0.0010
    prob_stop_al_minimo: float = 0.0
    semilla: int = 0

    def __post_init__(self) -> None:
        if not all(0 <= x < 1 for x in (self.comision, self.deslizamiento_grandes, self.deslizamiento_otras)):
            raise ValueError(f"Los costos deben ser fracciones entre 0 y 1: {self}")
        if not 0 <= self.prob_stop_al_minimo <= 1:
            raise ValueError(f"prob_stop_al_minimo debe estar entre 0 y 1: {self}")

    def por(self, factor: float) -> CostosCartera:
        """Los mismos costos multiplicados (1.5 = 50 % más caros)."""
        return replace(self, comision=self.comision * factor, deslizamiento_otras=self.deslizamiento_otras * factor,
                       deslizamiento_grandes=self.deslizamiento_grandes * factor)

    def deslizamiento(self, monedas: Iterable[str]) -> np.ndarray:
        """Deslizamiento de cada moneda."""
        return np.array([self.deslizamiento_grandes if m in GRANDES else self.deslizamiento_otras for m in monedas])


@dataclass(frozen=True)
class RiesgoCartera:
    """Límites de riesgo, como fracción (0.01 = 1 %).

    Attributes:
        por_operacion: pérdida planeada en cada compra, con costos.
        total: suma máxima de lo que planeaba arriesgar cada posición abierta.
        multiplo_atr, caida_maxima: iguales que en riesgo.Riesgo.
    """
    por_operacion: float = 0.01 / 30
    total: float = 0.01
    multiplo_atr: float = 2.0
    caida_maxima: float = 0.15

    def __post_init__(self) -> None:
        if not (0 < self.por_operacion <= self.total <= 1 and self.multiplo_atr > 0
                and 0.001 <= self.caida_maxima <= 1):
            raise ValueError(f"Límites de riesgo inválidos: {self}")


# =============================================================================
# 1. EL MERCADO EN UNA SOLA GRILLA DE HORAS
# =============================================================================

@dataclass(frozen=True)
class Mercado:
    """Precios de todas las monedas. Cada tabla tiene una fila por moneda y una columna por hora.

    Antes de la primera vela de una moneda los precios son NaN. Después de su
    muerte queda su último precio, que solo usa la prueba 4.

    Attributes:
        abre, minimo, cierra: precios de cada vela.
        opera: si hubo operaciones en esa hora.
        atr: ATR diario conocido en esa hora (ver estrategias._atr_diario).
        muere: hora a cuyo cierre la moneda se da por perdida. Si sigue viva,
            un número mayor que todas las horas.
        senales: por cada variante (velas_entrada, velas_salida), una fila por
            señal: moneda, enciende y apaga, como posiciones en la grilla.
        huellas: resumen exacto y resumen redondeado de los precios.
    """
    horas: pd.DatetimeIndex
    monedas: list[str]
    abre: np.ndarray
    minimo: np.ndarray
    cierra: np.ndarray
    opera: np.ndarray
    atr: np.ndarray
    muere: np.ndarray
    senales: dict[tuple[int, int], pd.DataFrame] = field(repr=False)
    huellas: tuple[str, str]

    def hora(self, fecha: pd.Timestamp) -> int:
        """Posición de una fecha en la grilla."""
        return int((fecha - self.horas[0]) / HORA)


def _encendidos(senal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vela en que se enciende cada señal y vela en que se apaga. Si no se apaga, el largo de la serie."""
    cambios = np.diff(np.r_[0, senal, 0])
    return np.flatnonzero(cambios == 1), np.flatnonzero(cambios == -1)


def armar_mercado(monedas: Iterable[Moneda], inicio: pd.Timestamp, fin: pd.Timestamp,
                  variantes: Iterable[tuple[int, int]] = ((480, 240),), senal: Callable = tendencia) -> Mercado:
    """Pone todas las monedas en la misma grilla de horas y calcula sus señales.

    La señal y el ATR se calculan con toda la historia de cada moneda, también
    la anterior a `inicio`.

    Args:
        monedas: se recorren una sola vez, para no tenerlas todas en memoria.
        inicio, fin: primera y última hora que se simulan.
        variantes: pares (velas_entrada, velas_salida).
        senal: función con la forma de estrategias.tendencia.

    Raises:
        ValueError: si el mercado no empieza un día 1, o si a una moneda le
            faltan horas. Las velas deben venir de monedas.separar_monedas.
    """
    if not (inicio.is_month_start and inicio == inicio.normalize()):
        raise ValueError("el mercado debe empezar el día 1 de un mes, a las 00:00")
    horas = pd.date_range(inicio, fin, freq=HORA)
    n, variantes = len(horas), list(variantes)
    nombres, muertes, filas = [], [], {c: [] for c in ['open', 'low', 'close', 'opera', 'atr']}
    encendidas: dict[tuple[int, int], list[pd.DataFrame]] = {v: [] for v in variantes}

    for k, m in enumerate(monedas):
        v = m.velas.assign(ticker=m.nombre)
        if (np.diff(v.index.to_numpy('datetime64[ns]')) != np.timedelta64(1, 'h')).any():
            raise ValueError(f"a {m.nombre} le faltan horas o están desordenadas")
        primera = int((v.index[0] - inicio) / HORA)                 # negativa si ya existía antes de `inicio`
        nombres.append(m.nombre)
        muertes.append(np.iinfo(np.int64).max if m.muere is None else int((m.muere - inicio) / HORA))
        for variante in variantes:
            s = senal(v, *variante)
            prende, apaga = _encendidos(s['senal'].to_numpy())
            # La señal de una moneda que murió termina con ella
            tabla = pd.DataFrame({'moneda': k, 'enciende': prende + primera,
                                  'apaga': np.minimum(np.where(apaga == len(v), n - primera, apaga) + primera, muertes[-1])})
            encendidas[variante].append(tabla[(tabla['enciende'] >= 0) & (tabla['enciende'] < n)])
        a = min(max(primera, 0), n)                                 # tramo de la grilla que ocupa la moneda
        b = max(min(primera + len(v), n), a)
        columnas = {'open': v['open'], 'low': v['low'], 'close': v['close'],
                    'opera': v['n_trades'] > 0, 'atr': s['ATR14']}
        for c, valores in columnas.items():
            fila = np.zeros(n, dtype=bool) if c == 'opera' else np.full(n, np.nan)
            fila[a:b] = valores.to_numpy()[a - primera:b - primera]
            if c in ('open', 'low', 'close') and b < n:
                fila[b:] = v['close'].iloc[-1]
            filas[c].append(fila)

    tablas = {c: np.array(f) for c, f in filas.items()}
    muere = np.array(muertes, dtype=np.int64)
    senales = {v: pd.concat(t, ignore_index=True) for v, t in encendidas.items()}
    return Mercado(horas, nombres, tablas['open'], tablas['low'], tablas['close'], tablas['opera'], tablas['atr'], muere,
                   senales, _huellas(horas, nombres, muere, tablas))


def _huellas(horas: pd.DatetimeIndex, nombres: list[str], muere: np.ndarray, tablas: dict) -> tuple[str, str]:
    """Resumen de todo lo que usa el motor: con los números exactos y a 8 decimales (ver registro.huella_datos)."""
    salida = []
    for decimales in (None, 8):
        h = hashlib.sha256('|'.join(nombres).encode('utf-8'))
        h.update(horas.to_numpy('datetime64[ns]').tobytes() + muere.tobytes())
        for t in tablas.values():
            h.update(t if decimales is None or t.dtype == bool else np.round(t, decimales) + 0.0)
        salida.append(h.hexdigest()[:12])
    return salida[0], salida[1]


# =============================================================================
# 2. QUÉ SEÑALES SE PUEDEN COMPRAR
# =============================================================================

def tabla_de_puestos(m: Mercado, listas: pd.DataFrame) -> np.ndarray:
    """Las listas mensuales como tabla: una fila por mes y una columna por puesto.

    Cada celda es la posición de la moneda en m.monedas, o -1 si ese mes hubo
    menos monedas.

    Raises:
        ValueError: si en algún mes no hay ninguna. Las reglas no dicen qué
            hacer entonces, así que hay que decidirlo antes de seguir.
    """
    posicion = {nombre: k for k, nombre in enumerate(m.monedas)}
    meses = m.horas[m.horas.is_month_start & (m.horas.hour == 0)]
    tabla = np.full((len(meses), int(listas['puesto'].max())), -1, dtype=np.int64)
    for k, mes in enumerate(meses):
        lista = listas[listas['mes'] == mes]
        tabla[k, lista['puesto'] - 1] = [posicion[nombre] for nombre in lista['moneda']]
        if lista.empty:
            raise ValueError(f"ninguna moneda cumple las reglas en {mes:%Y-%m}")
    return tabla


def mes_de_cada_hora(horas: pd.DatetimeIndex) -> np.ndarray:
    """Número del mes al que pertenece cada hora, desde 0."""
    meses = horas.year * 12 + horas.month
    return np.asarray(meses - meses[0], dtype=np.int64)


def senales_en_lista(m: Mercado, variante: tuple[int, int], puestos: np.ndarray) -> pd.DataFrame:
    """Señales que se encienden mientras su moneda está en la lista de ese mes.

    Returns:
        moneda, enciende, apaga y puesto (desde 0), en orden de llegada.
    """
    s = m.senales[variante]
    lista = puestos[mes_de_cada_hora(m.horas)[s['enciende']]]
    esta = lista == s['moneda'].to_numpy()[:, None]
    return (s.assign(puesto=esta.argmax(axis=1))[esta.any(axis=1)]
            .sort_values(['enciende', 'puesto'], ignore_index=True))


# =============================================================================
# 3. EL MOTOR
# =============================================================================

@compilar
def _alcanza(valor: float, limite: float) -> bool:
    """Lo mismo que riesgo.alcanza, escrito para poder compilarse."""
    return valor <= limite or abs(valor - limite) <= MARGEN * max(abs(valor), abs(limite))


@compilar
def _recorrer(abre, minimo, cierra, opera, atr, muere, desliz, moneda, enciende, apaga, peso, al_minimo,
              capital_inicial, por_operacion, riesgo_total, multiplo_atr, caida_maxima, comision, desde, hasta):
    """Recorre las horas en orden. Solo usa números y arreglos, para poder compilarse.

    Las señales deben venir ordenadas por `enciende`. En la hora i solo se
    conoce la señal y el ATR de la vela i-1, ya cerrada. Una señal de peso cero
    no pide turno: para las demás es como si no estuviera.
    """
    n = len(moneda)
    compra, venta, final = np.full(n, -1), np.full(n, -1), np.full(n, _SIN_OPERAR)
    cantidad, riesgo, comisiones = np.zeros(n), np.zeros(n), np.zeros(n)
    stop, pagado, recibido = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    capital, invertido = np.empty(hasta - desde), np.empty(hasta - desde)
    abiertas, esperan = np.empty(n, np.int64), np.empty(n, np.int64)
    n_abiertas, n_esperan, siguiente = 0, 0, 0
    efectivo, maximo, parada = capital_inicial, capital_inicial, -1

    for e in range(n):
        if peso[e] == 0:
            final[e] = _PESO_CERO
    while siguiente < n and enciende[siguiente] < desde:
        final[siguiente] = _ANTERIOR
        siguiente += 1

    for i in range(desde, hasta):
        if i > desde:
            # 1. Ventas en la apertura
            quedan = 0
            for j in range(n_abiertas):
                e = abiertas[j]
                m = moneda[e]
                if (parada >= 0 or apaga[e] < i) and opera[m, i]:
                    recibido[e] = abre[m, i] * (1 - desliz[m])
                    comisiones[e] += cantidad[e] * recibido[e] * comision
                    efectivo += cantidad[e] * recibido[e] * (1 - comision)
                    venta[e], final[e] = i, _PARADA if parada >= 0 else _SENAL
                else:
                    abiertas[quedan] = e
                    quedan += 1
            n_abiertas = quedan

            # 2. Compras en la apertura. Una señal nueva espera a la primera hora con
            #    operaciones, mientras siga encendida. Después de ese turno no hay otro.
            while siguiente < n and enciende[siguiente] < i:
                if peso[siguiente] > 0:
                    esperan[n_esperan] = siguiente
                    n_esperan += 1
                siguiente += 1
            if n_esperan > 0:
                antes = capital[i - 1 - desde]                              # capital al cierre de la vela anterior
                quedan, primera, costo, arriesgado = 0, n_abiertas, 0.0, 0.0
                for j in range(n_esperan):
                    e = esperan[j]
                    m = moneda[e]
                    if parada >= 0:
                        final[e] = _DETENIDA
                    elif apaga[e] < i or muere[m] <= i:
                        final[e] = _SIN_OPERAR
                    elif not opera[m, i]:
                        esperan[quedan] = e
                        quedan += 1
                    else:
                        entrada = abre[m, i] * (1 + desliz[m])
                        limite = entrada - multiplo_atr * atr[m, i - 1]
                        if not (atr[m, i - 1] > 0 and limite > 0) or _alcanza(abre[m, i], limite):
                            final[e] = _INVALIDA
                            continue
                        pago = entrada * (1 + comision)
                        recibo = limite * (1 - desliz[m]) * (1 - comision)
                        stop[e], pagado[e], riesgo[e] = limite, entrada, antes * por_operacion * peso[e]
                        cantidad[e] = riesgo[e] / (pago - recibo)
                        costo += cantidad[e] * pago
                        arriesgado += riesgo[e]
                        abiertas[n_abiertas] = e
                        n_abiertas += 1
                n_esperan = quedan

                if n_abiertas > primera:
                    ocupado = 0.0
                    for j in range(primera):
                        ocupado += riesgo[abiertas[j]]
                    parte = min(1.0, (riesgo_total * antes - ocupado) / arriesgado, efectivo / costo)
                    if parte <= MARGEN:                                     # no queda espacio: se pierden
                        for j in range(primera, n_abiertas):
                            e = abiertas[j]
                            cantidad[e], riesgo[e], stop[e], pagado[e], final[e] = 0.0, 0.0, np.nan, np.nan, _SIN_ESPACIO
                        n_abiertas = primera
                    else:
                        for j in range(primera, n_abiertas):
                            e = abiertas[j]
                            cantidad[e] *= parte
                            riesgo[e] *= parte
                            comisiones[e] = cantidad[e] * pagado[e] * comision
                            efectivo -= cantidad[e] * pagado[e] * (1 + comision)
                            compra[e], final[e] = i, _ABIERTA

        # 3. Stops, también en la hora de la compra. 4. Monedas que murieron
        quedan, valor = 0, 0.0
        for j in range(n_abiertas):
            e = abiertas[j]
            m = moneda[e]
            if _alcanza(minimo[m, i], stop[e]) and opera[m, i]:
                referencia = minimo[m, i] if al_minimo[e] else min(abre[m, i], stop[e])
                recibido[e] = referencia * (1 - desliz[m])
                comisiones[e] += cantidad[e] * recibido[e] * comision
                efectivo += cantidad[e] * recibido[e] * (1 - comision)
                venta[e], final[e] = i, _STOP
            elif muere[m] <= i:
                recibido[e], venta[e], final[e] = 0.0, i, _PERDIDA
            else:
                valor += cantidad[e] * cierra[m, i]
                abiertas[quedan] = e
                quedan += 1
        n_abiertas = quedan

        # 5. Al cierre: valorar la cuenta y revisar la caída máxima
        total = efectivo + valor
        maximo = max(maximo, total)
        if parada < 0 and _alcanza(total, maximo * (1 - caida_maxima)):
            parada = i
        capital[i - desde], invertido[i - desde] = total, valor

    return capital, invertido, compra, venta, final, cantidad, riesgo, stop, pagado, recibido, comisiones, parada


def simular(m: Mercado, senales: pd.DataFrame, costos: CostosCartera = CostosCartera(),
            riesgo: RiesgoCartera = RiesgoCartera(), capital_inicial: float = CAPITAL_CARTERA,
            desde: int = 0, hasta: int | None = None) -> tuple:
    """Corre el motor y devuelve sus arreglos tal como salen. Para un resultado legible, ver backtest_cartera.

    El azar de prob_stop_al_minimo se fija por señal: la misma semilla da el
    mismo destino a cada señal aunque cambien las operaciones anteriores. Una de
    peso cero también recibe su número, así que no cambia la suerte de las demás.

    Args:
        senales: moneda, enciende y apaga, en orden de llegada (ver
            senales_en_lista). Si trae `peso`, cada señal arriesga ese número de
            veces lo normal, y con cero no se compra.

    Raises:
        ValueError: si el capital o el período no sirven, si las señales vienen
            en desorden o sin moneda, o si algún peso no es un número desde cero.
    """
    hasta = len(m.horas) if hasta is None else hasta
    if not (math.isfinite(capital_inicial) and capital_inicial > 0 and 0 <= desde < hasta <= len(m.horas)):
        raise ValueError(f"capital o período inválidos: {capital_inicial}, {desde}, {hasta}")
    enciende = senales['enciende'].to_numpy(np.int64)
    if (np.diff(enciende) < 0).any():
        raise ValueError("las señales deben venir en orden de llegada")
    if not senales['moneda'].between(0, len(m.monedas) - 1).all():          # -1 sería la última de la tabla
        raise ValueError("hay señales sin moneda")
    peso = senales['peso'].to_numpy(float) if 'peso' in senales else np.ones(len(senales))
    if not (np.isfinite(peso) & (peso >= 0)).all():                         # indefinido, borraría su señal sin avisar
        raise ValueError("hay una señal sin un peso válido")
    usadas = enciende < hasta
    al_minimo = np.random.default_rng(costos.semilla).random(len(senales)) < costos.prob_stop_al_minimo
    return _recorrer(m.abre, m.minimo, m.cierra, m.opera, m.atr, m.muere, costos.deslizamiento(m.monedas),
                     senales['moneda'].to_numpy(np.int64)[usadas], enciende[usadas],
                     senales['apaga'].to_numpy(np.int64)[usadas], peso[usadas], al_minimo[usadas], float(capital_inicial),
                     float(riesgo.por_operacion), float(riesgo.total), float(riesgo.multiplo_atr),
                     float(riesgo.caida_maxima), float(costos.comision), desde, hasta)


@dataclass(frozen=True)
class ResultadoCartera:
    """Lo que devuelve backtest_cartera().

    Attributes:
        curva: capital e invertido al cierre de cada hora.
        senales: una fila por señal, también las que no se compraron, con la
            hora y el precio de compra y de venta, cómo terminó y su ganancia.
        metricas: una fila, 'CUENTA'.
    """
    curva: pd.DataFrame
    senales: pd.DataFrame
    metricas: pd.DataFrame


def backtest_cartera(m: Mercado, senales: pd.DataFrame, costos: CostosCartera = CostosCartera(),
                     riesgo: RiesgoCartera = RiesgoCartera(), capital_inicial: float = CAPITAL_CARTERA,
                     desde: int = 0, hasta: int | None = None) -> ResultadoCartera:
    """Corre la cuenta y ordena el resultado en tablas. Los argumentos son los de simular()."""
    (capital, invertido, compra, venta, final, cantidad, riesgo_, stop, pagado, recibido, comisiones,
     parada) = simular(m, senales, costos, riesgo, capital_inicial, desde, hasta)
    horas = m.horas[desde:desde + len(capital)]
    s = senales.iloc[:len(compra)].reset_index(drop=True)
    cerrada = venta >= 0
    bruto = np.where(cerrada, cantidad * (np.nan_to_num(recibido) - np.nan_to_num(pagado)), np.nan)
    tabla = pd.DataFrame({
        'moneda': [m.monedas[k] for k in s['moneda']],
        'enciende': m.horas[s['enciende']],
        'compra': m.horas[np.maximum(compra, 0)].where(compra >= 0),
        'venta': m.horas[np.maximum(venta, 0)].where(cerrada),
        'final': [FINALES[k] for k in final],
        'cantidad': cantidad, 'precio_compra': pagado, 'precio_venta': recibido, 'stop': stop,
        'riesgo': riesgo_, 'comision': comisiones, 'ganancia': bruto - np.where(cerrada, comisiones, np.nan)})

    curva = pd.DataFrame({'capital': capital, 'invertido': invertido}, index=horas)
    con_inicio = np.r_[capital_inicial, capital]
    ops = tabla[cerrada]
    metricas = {
        'retorno_total_pct': (capital[-1] / capital_inicial - 1) * 100,
        'max_drawdown_pct': float((con_inicio / np.maximum.accumulate(con_inicio) - 1).min() * 100),
        'num_operaciones': len(ops),
        'win_rate_pct': float((ops['ganancia'] > 0).mean() * 100) if len(ops) else 0.0,
        'salidas_por_stop': int((ops['final'] == STOP).sum()),
        'monedas_perdidas': int((ops['final'] == PERDIDA).sum()),
        'senales_sin_espacio': int((tabla['final'] == SIN_ESPACIO).sum()),
        'invertido_medio_pct': float(np.divide(invertido, capital, out=np.zeros_like(capital), where=capital > 0).mean() * 100),
        'comision_total': float(comisiones.sum()),
        'capital_final': float(capital[-1]),
        'posiciones_abiertas': int((tabla['final'] == ABIERTA).sum()),
        'detenido_el': '' if parada < 0 else str(m.horas[parada]),
    }
    return ResultadoCartera(curva, tabla, pd.DataFrame({'CUENTA': metricas}).T)


def conciliar_cartera(m: Mercado, r: ResultadoCartera, capital_inicial: float = CAPITAL_CARTERA) -> dict:
    """Recalcula la ganancia por otros dos caminos y exige que coincidan.

      - Motor: capital final - capital inicial.
      - Portafolio: la clase del Mes 1 procesa las mismas compras y ventas, con
        una posición por señal. Lo perdido se descuenta aparte, porque esa clase
        no acepta un precio de cero.
      - Hora a hora: cantidad que se tenía por el cambio de precio de cada hora.
    """
    compradas = r.senales[r.senales['compra'].notna()]
    ultima = m.hora(r.curva.index[-1])
    portafolio, perdido, por_hora = Portafolio(capital_inicial), 0.0, 0.0
    for fila in compradas.itertuples():
        k, clave = m.monedas.index(fila.moneda), f'{fila.Index}'
        portafolio.procesar_fill(clave, fila.cantidad, fila.precio_compra)
        a = m.hora(fila.compra)
        b = ultima if pd.isna(fila.venta) else m.hora(fila.venta)
        cierres = m.cierra[k, a:b + 1]
        # De la compra al cierre de esa hora, y luego de cierre a cierre
        por_hora += fila.cantidad * (cierres[0] - fila.precio_compra) + fila.cantidad * np.diff(cierres).sum()
        if fila.final == PERDIDA:
            perdido += fila.cantidad * fila.precio_compra
        elif pd.notna(fila.venta):
            portafolio.procesar_fill(clave, -fila.cantidad, fila.precio_venta)
        if pd.notna(fila.venta):
            por_hora -= fila.cantidad * (cierres[-1] - fila.precio_venta)
    comisiones = compradas['comision'].sum()
    abiertas = compradas[compradas['venta'].isna()]
    sin_cerrar = sum(portafolio.posiciones[f'{f.Index}'].pnl_no_realizado(m.cierra[m.monedas.index(f.moneda), ultima])
                     for f in abiertas.itertuples())
    motor = float(r.curva['capital'].iloc[-1] - capital_inicial)
    oop = sum(p.pnl_realizado for p in portafolio.posiciones.values()) + sin_cerrar - perdido - comisiones
    por_hora -= comisiones
    return {'motor': motor, 'portafolio': float(oop), 'hora_a_hora': float(por_hora),
            'coinciden': bool(np.allclose([oop, por_hora], motor, rtol=0, atol=1e-6))}


# =============================================================================
# 4. REGISTRO
# =============================================================================

def version_cartera() -> str:
    """Huella del código que simula la cuenta."""
    return _huella_archivos([Path(__file__).with_name(n) for n in CODIGO_CARTERA])


def correr_experimento_cartera(m: Mercado, senales: pd.DataFrame, estrategia: str, hipotesis: str, parametros: dict,
                               costos: CostosCartera = CostosCartera(), riesgo: RiesgoCartera = RiesgoCartera(),
                               capital_inicial: float = CAPITAL_CARTERA, ruta: Path = RUTA_REGISTRO,
                               desde: int = 0, hasta: int | None = None, senal: Callable = tendencia,
                               huellas: dict[str, str] | None = None) -> tuple[ResultadoCartera, int]:
    """Corre la cuenta y guarda el experimento. Es la única puerta para probar estrategias con ella.

    Hace lo mismo que registro.correr_experimento y escribe en la misma tabla,
    así que registro.contar_intentos cuenta juntas las variantes de todas las
    rondas.

    Args:
        senales: salida de senales_en_lista(), con su `peso` si no todas
            arriesgan lo normal. El peso también identifica el experimento.
        parametros: los números de esta variante, incluidas las monedas.
        senal: la función con que se armó el mercado; su código queda en el registro.
        huellas: lo que no cambia esta cuenta pero sí la validación a la que
            pertenece (ver validacion_ronda2.huellas_de_la_validacion).

    Raises:
        ValueError: si falta el nombre o la hipótesis.
        RuntimeError: si el registro ya tiene este experimento con otro resultado.
    """
    if not estrategia.strip() or not hipotesis.strip():
        raise ValueError("Todo experimento necesita nombre e hipótesis")
    hasta = len(m.horas) if hasta is None else hasta
    resultado = backtest_cartera(m, senales, costos, riesgo, capital_inicial, desde, hasta)
    metricas = _metricas_a_dict(resultado.metricas)

    compras = senales[['moneda', 'enciende', 'apaga']].to_numpy(np.int64).tobytes()
    pesos = [b'', b'']
    if 'peso' in senales and (senales['peso'] != 1).any():                  # si todas arriesgan lo normal, es la de siempre
        peso = senales['peso'].to_numpy(float)
        pesos = [peso.tobytes(), (np.round(peso, 8) + 0.0).tobytes()]
    exacta, _ = m.huellas
    entrada = [hashlib.sha256(h.encode('ascii') + compras + p).hexdigest()[:12] for h, p in zip(m.huellas, pesos)]
    datos = {'monedas': int(senales['moneda'].nunique()), 'desde': str(m.horas[0]), 'hasta': str(m.horas[hasta - 1]),
             'huella': exacta, 'entrada': entrada[0], 'entrada_redondeada': entrada[1], **(huellas or {})}
    if desde:
        datos['simulado_desde'] = str(m.horas[desde])
    monedas_py = _huella_archivos([Path(__file__).with_name('monedas.py')])
    codigo = f'motor:{version_cartera()} señal:{version_senal(senal)}+{monedas_py}'
    parametros, costos_, riesgo_ = (_normalizar(d) for d in (parametros, asdict(costos), asdict(riesgo)))
    identidad = {'estrategia': estrategia, 'parametros': parametros, 'datos': datos,
                 'capital': _normalizar(float(capital_inicial)), 'costos': costos_, 'riesgo': riesgo_,
                 'version_codigo': codigo}
    clave = hashlib.sha256(_json(identidad).encode('utf-8')).hexdigest()
    with closing(sqlite3.connect(ruta)) as con, con:
        con.execute(_TABLA)
        con.execute(
            'INSERT OR IGNORE INTO experimentos (clave, fecha, estrategia, hipotesis, parametros, datos, '
            'capital, costos, riesgo, version_codigo, metricas) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            (clave, datetime.now().isoformat(timespec='seconds'), estrategia, hipotesis, _json(parametros),
             _json(datos), capital_inicial, _json(costos_), _json(riesgo_), codigo, _json(metricas)))
        numero, guardadas = con.execute('SELECT id, metricas FROM experimentos WHERE clave = ?', (clave,)).fetchone()
    distintas = [k for k, x in json.loads(guardadas)['CUENTA'].items() if not _iguales(x, metricas['CUENTA'].get(k))]
    if distintas:
        raise RuntimeError(f"El experimento #{numero} ya existe con otro resultado: {distintas}")
    return resultado, numero
