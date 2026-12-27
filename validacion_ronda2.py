"""
validacion_ronda2.py — Módulo 16: las ocho pruebas de la ronda 2.

Aplica las reglas aprobadas en docs/HIPOTESIS_RONDA2.md: tendencia con unas 30
monedas en una sola cuenta, comparada con la misma estrategia en BTC y ETH.

Las corridas que prueban una regla quedan en el registro. Las 1.000 mezclas de
stops y las 1.000 versiones al azar no se registran una por una: son
remuestreos de una misma corrida, no ideas nuevas.

Uso, una sola vez y después de la auditoría:
    python validacion_ronda2.py --con-datos-reales
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import validacion
from analytics import agregar_indicadores
from cartera import (ABIERTA, CAPITAL_CARTERA, FINALES, CostosCartera, Mercado, ResultadoCartera, RiesgoCartera, armar_mercado,
                     conciliar_cartera, correr_experimento_cartera, mes_de_cada_hora, senales_en_lista, simular,
                     tabla_de_puestos)
from descarga import CARPETA_DATOS, INICIO_EXAMEN, cargar_velas_diseno
from descarga_ronda2 import huellas_de_archivos, version_datos
from estrategia import CAPITAL_INICIAL
from estrategias import tendencia
from laboratorio import senal_de_ejemplo
from monedas import GRANDES, HORA, al_menos, leer_monedas, supera
from registro import contar_intentos, correr_experimento, huella_datos, leer_registro, version_motor, version_senal
from riesgo import Riesgo
from validacion import (CAMBIO_SENSIBILIDAD, CARPETA_RESULTADOS, CORTE_TRAMOS, EXIGIDO, PERDIDA_MAXIMA_REGIMEN,
                        RETENCION_MINIMA, UMBRAL_MES, caida_maxima, cuenta_total, deflated_sharpe, sharpe_diario,
                        variantes_de_sensibilidad)

INICIO = pd.Timestamp('2020-01-01')
FIN = INICIO_EXAMEN - HORA                  # última hora de noviembre de 2025

REPETICIONES = 1_000                        # mezclas de stops y versiones al azar
REMUESTREOS = 10_000                        # intervalos y control contra la suerte
MESES_POR_BLOQUE = 6
HORAS_DE_BORDE = 90 * 24                    # el calendario al azar se corre al menos 90 días
EXIGIDO_AZAR = 0.995                        # prueba 3: parte de los calendarios al azar que hay que superar
PROPORCIONES = np.arange(1001) / 1000       # de 0 a 100 % en pasos de 0,1 puntos

# Huellas de los datos que se revisaron antes de la validación (están en origen.json). No se acepta ningún otro archivo
DATOS_REVISADOS = {
    'candidatas.parquet': '71a0eb730932', 'copias_quitadas.csv': '3d3d9958e5c3', 'diario_cierre.parquet': '72bf9875d7f3',
    'diario_operaciones.parquet': 'bf448243633d', 'diario_volumen.parquet': '63b1f81fb96a', 'listas.csv': '74288cb5c6cc',
    'monedas.parquet': 'dc9745fae8a6', 'velas_01.parquet': 'd5fe50b1b172'}

# Huella de las velas de la ronda 1, la misma que tienen sus experimentos en registro.db. Hace falta porque la prueba 6b
# vuelve a correr sus 17 variantes
RONDA1_REVISADA = '9bb021ea2bd8'
VARIANTES_RONDA1 = 17                       # las que ya tenía registro.db antes de esta ronda

ESTRATEGIA = 'tendencia_cartera'
TEXTO = ('La misma regla de tendencia funciona mejor si el riesgo total de 1 % se reparte entre unas 30 monedas '
         'que entre BTC y ETH.')
SOLO_GRANDES = 'BTC y ETH'


@dataclass(frozen=True)
class Variante:
    """Una de las diez formas de correr la estrategia en esta ronda."""
    nombre: str
    monedas: int | str = 30
    entrada: int = 480
    salida: int = 240
    multiplo_atr: float = 2.0

    @property
    def parametros(self) -> dict:
        return {'monedas': self.monedas, 'velas_entrada': self.entrada, 'velas_salida': self.salida}

    @property
    def riesgo(self) -> RiesgoCartera:
        """El 1 % total, dividido entre el número de monedas de la variante."""
        cuantas = len(GRANDES) if self.monedas == SOLO_GRANDES else self.monedas
        return RiesgoCartera(por_operacion=0.01 / cuantas, total=0.01, multiplo_atr=self.multiplo_atr)


PRINCIPAL = Variante('principal')
COMPARACION = Variante('comparación', monedas=SOLO_GRANDES)


def variantes_de_la_prueba_7() -> list[Variante]:
    """Las 480 velas, las 240 velas, el stop y el número de monedas, 20 % abajo y arriba, de a uno."""
    p, salida = PRINCIPAL, []
    for factor in (1 - CAMBIO_SENSIBILIDAD, 1 + CAMBIO_SENSIBILIDAD):
        entrada, sale, cuantas = (round(x * factor) for x in (p.entrada, p.salida, p.monedas))
        multiplo = round(p.multiplo_atr * factor, 10)
        salida += [Variante(f'entrada {entrada}', entrada=entrada), Variante(f'salida {sale}', salida=sale),
                   Variante(f'stop a {multiplo} ATR', multiplo_atr=multiplo), Variante(f'{cuantas} monedas', monedas=cuantas)]
    return salida


@dataclass(frozen=True)
class Datos:
    """Todo lo que necesitan las ocho pruebas.

    Attributes:
        mercado: precios y señales de todas las monedas.
        puestos: ver cartera.tabla_de_puestos, con 36 puestos.
        velas_ronda1: velas de BTC y ETH con sus indicadores, para las 17
            variantes de la ronda 1.
    """
    mercado: Mercado
    puestos: np.ndarray
    velas_ronda1: pd.DataFrame = field(repr=False)

    def puestos_de(self, v: Variante) -> np.ndarray:
        """La lista de cada mes para una variante."""
        if v.monedas != SOLO_GRANDES:
            return self.puestos[:, :v.monedas]
        fila = [self.mercado.monedas.index(g) for g in GRANDES]
        return np.tile(np.array(fila, dtype=np.int64), (len(self.puestos), 1))

    def senales(self, v: Variante) -> pd.DataFrame:
        return senales_en_lista(self.mercado, (v.entrada, v.salida), self.puestos_de(v))


def version_completa(funcion: Callable) -> str:
    """Huella de todo el código del proyecto que usa una función: su archivo y los que importa, directa o indirectamente.

    version_senal los sigue uno por uno, pero deja fuera el motor de la ronda 1.
    Aquí también cuenta: la prueba 6b vuelve a correr las 17 variantes de esa
    ronda, y cambiar una comisión en costos.py mueve su límite.
    """
    return f'{version_senal(funcion)}+{version_motor()}'


def huellas_de_la_validacion(datos: Datos) -> dict[str, str]:
    """Con qué listas y con qué código se hizo una validación. Queda en cada fila del registro.

    La cuenta puede salir igual con otra lista, porque solo depende de las
    monedas que compró. Las pruebas 3, 4 y 8 no: usan la lista completa.
    """
    return {'listas': hashlib.sha256(np.ascontiguousarray(datos.puestos)).hexdigest()[:12],
            'pruebas': version_completa(validar)}


# =============================================================================
# HERRAMIENTAS DE LAS PRUEBAS
# =============================================================================

def mover_calendario(senales: pd.DataFrame, puestos: np.ndarray, meses: np.ndarray, salto: int) -> pd.DataFrame:
    """Prueba 3: corre todas las señales `salto` horas, como si el período fuera un círculo.

    Cada señal conserva su duración y su puesto por volumen: pasa a la moneda
    que tenía ese puesto en la lista de la nueva fecha. Las que eran simultáneas
    siguen siéndolo. Una señal que cruza el final se cierra ahí: se vende en la
    apertura de la última hora, con sus costos. Si en esa hora la moneda no
    opera, no se puede vender, y la posición queda abierta a su último precio.

    Args:
        puestos: la lista de cada mes.
        meses: número de mes de cada hora (ver cartera.mes_de_cada_hora).

    Raises:
        ValueError: si en la nueva fecha no existe el puesto de alguna señal.
    """
    horas = len(meses)
    enciende = (senales['enciende'].to_numpy() + salto) % horas
    apaga = np.minimum(enciende + (senales['apaga'] - senales['enciende']).to_numpy(), horas - 2)
    puesto = senales['puesto'].to_numpy()
    moneda = puestos[meses[enciende], puesto]
    if (moneda < 0).any():
        raise ValueError("hay un mes con menos monedas que puestos: la prueba 3 no dice a cuál pasar la señal")
    orden = np.lexsort((puesto, enciende))
    return pd.DataFrame({'moneda': moneda[orden], 'enciende': enciende[orden], 'apaga': apaga[orden],
                         'puesto': puesto[orden]})


def ganancia_final(capital: np.ndarray) -> float:
    """USDT ganados al terminar, frente al capital inicial."""
    return float(capital[-1] - CAPITAL_CARTERA)


def quedan_abiertas(final: np.ndarray) -> int:
    """Cuántas posiciones siguen abiertas al terminar. `final` es el que devuelve cartera.simular."""
    return int((final == FINALES.index(ABIERTA)).sum())


def calendarios_al_azar(datos: Datos, medir: Callable[[np.ndarray], object] = ganancia_final) -> tuple[np.ndarray, int]:
    """Prueba 3: corre la cuenta con cada calendario al azar y mide el resultado.

    Args:
        medir: qué se anota de cada cuenta, a partir de su capital hora por hora.

    Returns:
        (una medida por calendario, en el orden de las semillas; cuántas
        posiciones quedaron abiertas en total porque su moneda no operaba en la
        última hora).
    """
    m, principal, lista = datos.mercado, datos.senales(PRINCIPAL), datos.puestos_de(PRINCIPAL)
    meses, medidas, abiertas = mes_de_cada_hora(m.horas), [], 0
    for semilla in range(REPETICIONES):
        salto = int(np.random.default_rng(semilla).integers(HORAS_DE_BORDE, len(meses) - HORAS_DE_BORDE, endpoint=True))
        capital, _, _, _, final, *_ = simular(m, mover_calendario(principal, lista, meses, salto), riesgo=PRINCIPAL.riesgo)
        medidas.append(medir(capital))
        abiertas += quedan_abiertas(final)
    return np.array(medidas), abiertas


def agitacion(datos: Datos) -> float:
    """Cuánto más se mueve el precio durante las señales de la estrategia que con el calendario corrido.

    Es el promedio de los cambios de cada hora al cuadrado, frente al ATR de la
    compra. Con 1 se moverían igual. No es exactamente una varianza, porque no se
    le quita el cambio medio: una subida constante también cuenta.

    Una señal de tendencia dura cuando el precio sube mucho, y entonces cada
    hora mueve más dinero. Con el calendario corrido eso se pierde, y por eso la
    prueba 3 exige superar a más del 95 % de los calendarios. Solo informa: si
    con datos reales es mucho mayor que en el ensayo, la prueba 3 vale menos.
    """
    m, principal, lista = datos.mercado, datos.senales(PRINCIPAL), datos.puestos_de(PRINCIPAL)
    meses = mes_de_cada_hora(m.horas)
    acumulado = np.cumsum(np.nan_to_num(m.cierra - m.abre) ** 2, axis=1)

    def media(senales: pd.DataFrame) -> float:
        k, a, b = (senales[c].to_numpy() for c in ('moneda', 'enciende', 'apaga'))
        b = np.minimum(b, len(meses) - 1)
        sirve = (b > a) & (m.atr[k, a] > 0)
        k, a, b = k[sirve], a[sirve], b[sirve]
        return ((acumulado[k, b] - acumulado[k, a]) / m.atr[k, a] ** 2).sum() / (b - a).sum()
    corridos = [media(mover_calendario(principal, lista, meses, int(x)))
                for x in np.linspace(HORAS_DE_BORDE, len(meses) - HORAS_DE_BORDE, 12)]
    return float(media(principal) / np.mean(corridos))


def repartir(valor: np.ndarray, efectivo: np.ndarray, proporciones: np.ndarray, en_lista: np.ndarray, opera: np.ndarray,
             al_comprar: np.ndarray, al_vender: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Un ajuste del rival, con costos: cuánto queda en cada moneda y cuánto en efectivo.

    Cada cuenta puede tener invertida su proporción fija del capital, y nada más.
    Una moneda que no opera en esta hora no se toca, y su valor ocupa parte de
    esa proporción. Las monedas de la lista que sí operan quedan todas iguales,
    con lo más que permitan dos topes:
      - la parte de cada una, que es la proporción entre todas las de la lista;
      - lo que queda de la proporción al descontar lo que no se puede vender.
    Lo demás es efectivo.

    Args:
        valor: USDT en cada moneda antes del ajuste. Una fila por cuenta y una
            columna por moneda.
        efectivo, proporciones: un valor por cuenta.
        en_lista, opera, al_comprar, al_vender: un valor por moneda.

    Returns:
        (USDT en cada moneda, efectivo) después de pagar los costos.
    """
    inmovil = np.where(opera, 0, valor).sum(axis=1)
    de_la_lista, abiertas = max(int(en_lista.sum()), 1), max(int((en_lista & opera).sum()), 1)
    antes = capital = efectivo + valor.sum(axis=1)
    for _ in range(30):                                         # el costo depende de lo que se ajusta, y al revés
        tope = capital * proporciones
        libre = np.where(supera(tope, inmovil), tope - inmovil, 0)
        nuevo = np.where(opera, np.minimum(tope / de_la_lista, libre / abiertas)[:, None] * en_lista, valor)
        cambio = nuevo - valor
        capital = antes - np.where(cambio > 0, cambio * al_comprar, -cambio * al_vender).sum(axis=1)
    return nuevo, capital - nuevo.sum(axis=1)


def curva_del_rival(m: Mercado, listas: np.ndarray, costos: CostosCartera, proporciones: np.ndarray) -> Iterator[np.ndarray]:
    """Prueba 4: comprar y mantener una proporción fija del capital, con ajuste mensual y costos.

    En la primera hora de cada mes ajusta lo que opera en esa hora (ver
    repartir). Si algo no opera, repite el ajuste en la primera hora en que
    vuelva a operar. Una moneda que dejó de operar para siempre se queda a su
    último precio hasta el final.

    Cada decisión usa solo lo que se sabe en esa hora: no mira si una moneda va a
    volver a operar. Y cada proporción es una cuenta aparte: lo que espera y lo
    que ajusta no depende de qué otras se calculen al mismo tiempo.

    Yields:
        Capital al cierre de cada hora, por tramos seguidos. Una fila por
        proporción y una columna por hora.
    """
    des = costos.deslizamiento(m.monedas)
    al_comprar = (1 + des) * (1 + costos.comision) - 1
    al_vender = 1 - (1 - des) * (1 - costos.comision)
    meses = mes_de_cada_hora(m.horas)
    bordes = np.r_[np.flatnonzero(np.diff(meses, prepend=-1)), len(meses)]
    tiene = np.zeros((len(proporciones), len(m.monedas)))       # unidades de cada moneda
    efectivo = np.full(len(proporciones), CAPITAL_CARTERA)

    for lista, a, b in zip(listas, bordes[:-1], bordes[1:], strict=True):
        lista = lista[lista >= 0]
        usadas = np.union1d(np.flatnonzero(tiene.any(axis=0)), lista)       # si solo la tiene otra cuenta, vale 0 en esta
        en_lista, desde = np.isin(usadas, lista), a
        faltan = en_lista | (tiene[:, usadas] > 0)              # lo que cada cuenta no ha podido ajustar este mes
        alguna = faltan.any(axis=0)
        for h in range(a, b):
            opera = m.opera[usadas, h]
            if not (alguna & opera).any():
                continue
            if desde < h:
                yield efectivo[:, None] + tiene[:, usadas] @ m.cierra[usadas, desde:h]
                desde = h
            cuentas = np.flatnonzero((faltan & opera).any(axis=1))
            unidades, precio = tiene[np.ix_(cuentas, usadas)], m.abre[usadas, h]
            nuevo, efectivo[cuentas] = repartir(unidades * precio, efectivo[cuentas], proporciones[cuentas], en_lista, opera,
                                                al_comprar[usadas], al_vender[usadas])
            tiene[np.ix_(cuentas, usadas)] = np.where(opera, nuevo / precio, unidades)
            faltan[cuentas] &= ~opera
            alguna = faltan.any(axis=0)
            if not alguna.any():
                break
        yield efectivo[:, None] + tiene[:, usadas] @ m.cierra[usadas, desde:b]


def rival(m: Mercado, listas: np.ndarray, costos: CostosCartera, proporciones: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Capital final y caída máxima de cada proporción del rival (ver curva_del_rival)."""
    maximo, caida = np.full(len(proporciones), CAPITAL_CARTERA), np.zeros(len(proporciones))
    for curva in curva_del_rival(m, listas, costos, proporciones):
        picos = np.maximum(maximo[:, None], np.maximum.accumulate(curva, axis=1))
        caida = np.maximum(caida, (1 - curva / picos).max(axis=1))
        maximo = picos[:, -1]
    return curva[:, -1], caida


def mejor_rival(m: Mercado, listas: np.ndarray, costos: CostosCartera, caida_propia: float) -> tuple[float, float]:
    """Ganancia y proporción invertida del mejor rival que no cae más que la estrategia."""
    final, caida = rival(m, listas, costos, PROPORCIONES)
    permitido = np.where(al_menos(caida_propia, caida), final, -np.inf)
    k = int(permitido.argmax())
    return float(final[k] - CAPITAL_CARTERA), float(PROPORCIONES[k])


def sortear_meses(cuantos: int, semilla: int = 0) -> np.ndarray:
    """Remuestreos de bloques de seis meses seguidos. El calendario se trata como un círculo.

    Returns:
        Una fila por remuestreo, con `cuantos` números de mes.
    """
    azar = np.random.default_rng(semilla)
    inicios = azar.integers(0, cuantos, (REMUESTREOS, math.ceil(cuantos / MESES_POR_BLOQUE)))
    return ((inicios[:, :, None] + np.arange(MESES_POR_BLOQUE)) % cuantos).reshape(REMUESTREOS, -1)[:, :cuantos]


def _sumas_por_mes(x: np.ndarray, dias: pd.DatetimeIndex) -> np.ndarray:
    """Suma los valores diarios de cada mes. `x` tiene un día por fila."""
    return pd.DataFrame(x, index=dias).groupby([dias.year, dias.month]).sum().to_numpy()


def riesgo_o_nada(media: np.ndarray, desviacion: np.ndarray, quieta: np.ndarray) -> np.ndarray:
    """Entre qué se divide la media para sacar un Sharpe, cuando la desviación puede ser cero.

    Una cuenta quieta, sin un solo cambio en todo el período, ni gana ni arriesga,
    y su Sharpe vale 0 (regla aprobada por Kaiser el 27 de diciembre de 2026).
    Aquí sale infinito, y 0 / infinito es 0.

    Si la cuenta se movió y la desviación es cero, o tan pequeña que solo puede
    ser redondeo, su Sharpe no existe. Sale NaN, y la validación se detiene.
    """
    return np.where(quieta, np.inf, np.where(desviacion > 1e-6 * np.abs(media), desviacion, np.nan))


def sharpe_de(capital: pd.Series) -> tuple[float, np.ndarray]:
    """Sharpe por día y rendimientos diarios de una cuenta. Ver riesgo_o_nada() si la cuenta no se movió."""
    x = sharpe_diario(capital, CAPITAL_CARTERA)[1]
    return float(x.mean() / riesgo_o_nada(x.mean(), x.std(ddof=1), not x.any())), x


def suerte_maxima(retornos: np.ndarray, dias: pd.DatetimeIndex, sorteos: np.ndarray) -> float:
    """Prueba 6b: percentil 95 del mayor Sharpe diario que daría el azar entre todas las variantes.

    A cada variante se le quita su media, así que lo que gane en un remuestreo
    es solo suerte. Todas se remuestrean con los mismos meses.
    """
    media = retornos.mean(axis=0)
    riesgo = riesgo_o_nada(media, retornos.std(axis=0, ddof=1), ~retornos.any(axis=0))
    sumas = _sumas_por_mes(retornos - media, dias)[sorteos].sum(axis=1)
    cuantos = _sumas_por_mes(np.ones((len(dias), 1)), dias)[sorteos].sum(axis=1)
    return float(np.percentile((sumas / cuantos / riesgo).max(axis=1), 95))


def intervalo_diferencia(a: np.ndarray, b: np.ndarray, dias: pd.DatetimeIndex, sorteos: np.ndarray) -> dict:
    """Intervalo del 95 % de Sharpe(a) - Sharpe(b), anual, remuestreando las dos cuentas juntas.

    En un sorteo puede tocar una cuenta quieta: por ejemplo, después de su parada.
    Ahí su Sharpe vale 0. Para que eso no ayude a la estrategia, el intervalo se
    calcula también sin esos sorteos, y decide el límite inferior más bajo de los
    dos (regla aprobada por Kaiser el 27 de diciembre de 2026). Si son todos, no
    hay segundo cálculo, y el límite no pasa de 0: no se demuestra nada.

    Returns:
        'intervalo', con todos los sorteos; 'sorteos_quietos', cuántos tienen
        alguna cuenta quieta; 'sin_quietos', el intervalo sin ellos, o None si no
        hay ninguno o si lo son todos; y 'limite_inferior', el que decide.
    """
    def sharpes(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n, suma, cuadrados = (_sumas_por_mes(y[:, None], dias)[:, 0][sorteos].sum(axis=1)
                              for y in (np.ones(len(x)), x, x ** 2))
        quieta, desviacion = cuadrados == 0, np.sqrt(np.maximum(cuadrados - suma ** 2 / n, 0) / (n - 1))
        return suma / n / riesgo_o_nada(suma / n, desviacion, quieta), quieta
    (de_a, quieta_a), (de_b, quieta_b) = sharpes(a), sharpes(b)
    diferencia, quietos = (de_a - de_b) * math.sqrt(365), quieta_a | quieta_b

    def intervalo(x: np.ndarray) -> tuple[float, float]:
        return float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))
    todos, sin_quietos, limite = intervalo(diferencia), None, math.inf
    if quietos.all():
        limite = 0.0
    elif quietos.any():
        sin_quietos = intervalo(diferencia[~quietos])
        limite = sin_quietos[0]
    return {'intervalo': todos, 'sorteos_quietos': int(quietos.sum()), 'sin_quietos': sin_quietos,
            'limite_inferior': min(todos[0], limite)}


def tipo_de_cada_mes(m: Mercado, listas: np.ndarray) -> np.ndarray:
    """'subida', 'caída' o 'lateral', según el cambio promedio de las monedas elegidas el día 1."""
    meses = mes_de_cada_hora(m.horas)
    bordes = np.r_[np.flatnonzero(np.diff(meses, prepend=-1)), len(meses)]
    cambio = np.array([(m.cierra[lista[lista >= 0], b - 1] / m.abre[lista[lista >= 0], a] - 1).mean()
                       for lista, a, b in zip(listas, bordes[:-1], bordes[1:], strict=True)])
    return np.where(supera(cambio, UMBRAL_MES), 'subida', np.where(supera(-UMBRAL_MES, cambio), 'caída', 'lateral'))


def retornos_ronda1(velas: pd.DataFrame, **registro) -> dict[str, np.ndarray]:
    """Rendimientos diarios de las 17 variantes de la ronda 1, para la prueba 6b.

    Las vuelve a correr por la puerta del registro. Como son idénticas a las que
    ya están, no agrega ninguna: solo comprueba que dan lo mismo.
    """
    inicial = CAPITAL_INICIAL * velas['ticker'].nunique()

    def correr(*args, **k) -> np.ndarray:
        return sharpe_diario(cuenta_total(correr_experimento(velas, *args, **k, **registro)[0]), inicial)[1]
    salida = {'ejemplo_mes1': correr('ejemplo_mes1', 'Ninguna ventaja esperada: solo comprueba que el motor '
                                     'funciona con datos reales.', {}, senal_de_ejemplo)}
    for h in validacion.HIPOTESIS.values():
        for nombre, p, r in [('principal', h.parametros, Riesgo()), *variantes_de_sensibilidad(h.parametros)]:
            salida[f'{h.nombre}: {nombre}'] = correr(h.nombre, h.texto, p, h.generar, riesgo=r)
    return salida


def versiones_corridas(**registro) -> int:
    """Con cuántas versiones distintas se han corrido las ocho pruebas, según el registro.

    Las reglas dicen que cambiarlas después de ver un resultado cuenta como una
    variante nueva. registro.contar_intentos no lo nota si la señal y sus números
    siguen iguales, por ejemplo al bajar el límite de una prueba. Aquí cuenta
    toda versión de las listas o del código que usan las pruebas (ver
    version_completa). También una corrección técnica: así nadie tiene que
    decidir, después de ver un resultado, si un cambio era de reglas o no.
    """
    filas = leer_registro(**registro)
    if filas.empty:
        return 0
    filas = filas[filas['estrategia'] == ESTRATEGIA]
    return len({(d.get('listas'), d.get('pruebas'), codigo)
                for d, codigo in zip(filas['datos'].map(json.loads), filas['version_codigo'])})


def cifras_indefinidas(cifras: dict | list | tuple, dentro_de: str = '') -> list[str]:
    """Nombres de las cifras que no son un número finito. Con una sola no se puede aprobar ni descartar nada.

    También busca dentro de grupos y de listas, donde el nombre es el puesto.
    """
    malas = []
    for nombre, x in cifras.items() if isinstance(cifras, dict) else enumerate(cifras, start=1):
        if isinstance(x, (dict, list, tuple)):
            malas += cifras_indefinidas(x, f'{dentro_de}{nombre}, ')
        elif isinstance(x, float) and not math.isfinite(x):
            malas.append(f'{dentro_de}{nombre}')
    return malas


def gana_mas(ganancia: float | np.ndarray, que: float | np.ndarray = 0.0) -> bool | np.ndarray:
    """Si una ganancia en USDT es mayor que otra. Un empate que movió el redondeo no es ganar."""
    return supera(ganancia, que, escala=CAPITAL_CARTERA)


def es_positivo(cifra: float) -> bool:
    """Si un Sharpe o un porcentaje es mayor que cero, con el mismo cuidado."""
    return bool(supera(cifra, 0, escala=1))


def decidir(aprobadas: set[int], sharpe: float, sharpe_base: float, limite_diferencia: float) -> str:
    """Los tres resultados posibles de la ronda (ver 'Cómo se decide' en las reglas)."""
    mejor = es_positivo(sharpe) and es_positivo(sharpe - sharpe_base)
    if mejor and {1, 2, 3, 8} <= aprobadas and es_positivo(limite_diferencia):
        return 'mejora demostrada'
    if mejor and {1, 3, 8} <= aprobadas:
        return 'mejora sin demostrar'
    return 'no mejora'


# =============================================================================
# LAS OCHO PRUEBAS
# =============================================================================

NOMBRES = {1: 'Costos', 2: 'Datos nuevos', 3: 'Contra el azar', 4: 'Contra comprar y mantener',
           5: 'Intervalo de confianza', 6: 'Corrección por intentos', 7: 'Sensibilidad', 8: 'Tipo de mercado'}

# La columna 'Aprueba si' de las reglas. Reciben las cifras que calcula validar()
APRUEBA_SI: dict[int, Callable[[dict], bool]] = {
    1: lambda c: (gana_mas(c['costos_por_1_5']) and gana_mas(c['stops_al_minimo'])
                  and c['mezclas_que_ganan'] >= EXIGIDO * REPETICIONES),
    2: lambda c: (es_positivo(c['sharpe_hasta_2022']) and es_positivo(c['sharpe_desde_2023'])
                  and al_menos(c['sharpe_desde_2023'], RETENCION_MINIMA * c['sharpe_hasta_2022'])),
    3: lambda c: c['azar_superado'] >= EXIGIDO_AZAR * REPETICIONES,
    4: lambda c: all(gana_mas(c['ganancia'], r['ganancia']) for r in c['rivales'].values()),
    5: lambda c: es_positivo(c['mensual_limite_inferior']),
    6: lambda c: al_menos(c['sharpe_corregido'], EXIGIDO) and es_positivo(c['sharpe_anual'] - c['sharpe_de_la_suerte']),
    7: lambda c: all(gana_mas(g) for g in c['sensibilidad'].values()),
    8: lambda c: not c['parada'] and all(al_menos(g, -PERDIDA_MAXIMA_REGIMEN * CAPITAL_CARTERA)
                                         for g in c['por_tipo_de_mes'].values()),
}


def validar(datos: Datos, avisar: Callable[[str], None] = print, senal: Callable = tendencia,
            **registro) -> tuple[dict, pd.DataFrame]:
    """Aplica las ocho pruebas y decide.

    Args:
        senal: la función con que se armó el mercado (los tests usan otras).
        registro: argumentos extra para el registro (los tests cambian `ruta`).

    Raises:
        RuntimeError: si los tres cálculos de ganancia no coinciden, si el
            registro tiene variantes que no se tuvieron en cuenta, o si alguna
            cifra queda indefinida.

    Returns:
        (cifras, capital de la estrategia y de la comparación, hora por hora).
    """
    m, principal, lista = datos.mercado, datos.senales(PRINCIPAL), datos.puestos_de(PRINCIPAL)
    corte, anual, huellas = m.hora(CORTE_TRAMOS), math.sqrt(365), huellas_de_la_validacion(datos)

    def correr(v: Variante = PRINCIPAL, costos: CostosCartera = CostosCartera(), **periodo) -> ResultadoCartera:
        return correr_experimento_cartera(m, datos.senales(v), ESTRATEGIA, TEXTO, v.parametros, costos, v.riesgo,
                                          senal=senal, huellas=huellas, **periodo, **registro)[0]

    def ganancia(r: ResultadoCartera) -> float:
        return ganancia_final(r.curva['capital'].to_numpy())

    def rapida(senales: pd.DataFrame, costos: CostosCartera = CostosCartera()) -> float:
        return ganancia_final(simular(m, senales, costos, PRINCIPAL.riesgo)[0])

    base, comparacion = correr(), correr(COMPARACION)
    if not all(conciliar_cartera(m, r)['coinciden'] for r in (base, comparacion)):
        raise RuntimeError("Los tres cálculos de ganancia no coinciden: no se puede validar")
    sensibles = {v.nombre: correr(v) for v in variantes_de_la_prueba_7()}
    diarios = {n: sharpe_de(r.curva['capital'])[1]
               for n, r in {PRINCIPAL.nombre: base, COMPARACION.nombre: comparacion, **sensibles}.items()}
    diarios |= retornos_ronda1(datos.velas_ronda1, **registro)
    if contar_intentos(**registro) != len(diarios):
        raise RuntimeError(f"El registro tiene {contar_intentos(**registro)} variantes y aquí hay {len(diarios)}. "
                           "Toda idea que se haya probado debe contarse, también las descartadas")

    capital, dias = base.curva['capital'], base.curva.resample('1D').last().index
    sharpe, propios = sharpe_de(capital)
    sharpe_base = sharpe_de(comparacion.curva['capital'])[0]
    versiones = versiones_corridas(**registro)
    caida = caida_maxima(np.r_[CAPITAL_CARTERA, capital])
    c: dict = {'ganancia': ganancia(base), 'caida_maxima_pct': caida * 100, 'sharpe_anual': sharpe * anual,
               'variantes': len(diarios) + versiones - 1, 'versiones_de_las_pruebas': versiones}
    pruebas: list[dict] = []

    def exigir_cifras(cifras: dict) -> None:
        if malas := cifras_indefinidas(cifras):
            raise RuntimeError(f"hay cifras indefinidas, no se puede validar: {'; '.join(malas)}")

    def anotar(numero: int, detalle: str) -> None:
        exigir_cifras(c)
        aprobada = bool(APRUEBA_SI[numero](c))
        pruebas.append({'numero': numero, 'nombre': NOMBRES[numero], 'aprobada': aprobada, 'detalle': detalle})
        avisar(f"  {numero}. {NOMBRES[numero]:<28}{'APRUEBA' if aprobada else 'FALLA':<9}{detalle}")

    # 1. Costos
    mezclas = np.array([rapida(principal, CostosCartera(prob_stop_al_minimo=0.5, semilla=s)) for s in range(REPETICIONES)])
    c |= {'costos_por_1_5': ganancia(correr(costos=CostosCartera().por(1.5))),
          'stops_al_minimo': ganancia(correr(costos=CostosCartera(prob_stop_al_minimo=1))),
          'mezclas_que_ganan': int(gana_mas(mezclas).sum()),
          'mezclas_percentiles': {str(p): float(np.percentile(mezclas, p)) for p in (5, 50, 95)}}
    anotar(1, f"costos x1,5: {c['costos_por_1_5']:+,.0f} | stops al mínimo: {c['stops_al_minimo']:+,.0f} | "
              f"ganan {c['mezclas_que_ganan']} de {REPETICIONES} mezclas")

    # 2. Datos nuevos: cuenta nueva en cada tramo; la señal conoce la historia anterior
    for nombre, periodo in {'sharpe_hasta_2022': {'hasta': corte}, 'sharpe_desde_2023': {'desde': corte}}.items():
        c[nombre] = sharpe_de(correr(**periodo).curva['capital'])[0] * anual
    anotar(2, f"Sharpe anual hasta 2022: {c['sharpe_hasta_2022']:.2f} | desde 2023: {c['sharpe_desde_2023']:.2f}")

    # 3. Contra el azar
    azar, sin_cerrar = calendarios_al_azar(datos)
    c |= {'azar_superado': int(gana_mas(c['ganancia'], azar).sum()), 'agitacion': agitacion(datos),
          'azar_posiciones_sin_cerrar': sin_cerrar,
          'azar_percentiles': {str(p): float(np.percentile(azar, p)) for p in (5, 50, 95, 99.5)}}
    anotar(3, f"supera a {c['azar_superado']} de {REPETICIONES} calendarios al azar "
              f"(mediana del azar: {np.median(azar):+,.0f}) | agitación {c['agitacion']:.1f}"
              + (f" | {sin_cerrar} posiciones al azar no se pudieron vender al final" if sin_cerrar else ''))

    # 4. Contra comprar y mantener
    rivales = {n: mejor_rival(m, x, CostosCartera(), caida)
               for n, x in {SOLO_GRANDES: datos.puestos_de(COMPARACION), 'la lista': lista}.items()}
    c['rivales'] = {n: {'ganancia': g, 'invertido': p} for n, (g, p) in rivales.items()}
    anotar(4, f"ganancia {c['ganancia']:+,.0f}, cayendo {caida:.1%} | "
              + ' | '.join(f"{n}: {g:+,.0f} invirtiendo {p:.1%}" for n, (g, p) in rivales.items()))

    # 5. Intervalo de confianza
    fin_de_mes = capital.resample('MS').last().to_numpy()
    mensual = (fin_de_mes / np.r_[CAPITAL_CARTERA, fin_de_mes[:-1]] - 1) * 100
    sorteos = sortear_meses(len(mensual))
    c |= {'mensual_medio_pct': float(mensual.mean()),
          'mensual_limite_inferior': float(np.percentile(mensual[sorteos].mean(axis=1), 2.5))}
    anotar(5, f"media mensual {c['mensual_medio_pct']:+.3f} % | límite inferior {c['mensual_limite_inferior']:+.3f} % | "
              f"{len(mensual)} meses")

    # 6. Corrección por intentos
    z = (propios - propios.mean()) / (propios.std() or 1.0)
    c |= {'sharpe_corregido': deflated_sharpe(sharpe, len(propios), float((z ** 3).mean()), float((z ** 4).mean()),
                                              1 / (len(propios) - 1), c['variantes']),
          'sharpe_de_la_suerte': suerte_maxima(np.column_stack(list(diarios.values())), dias, sorteos) * anual}
    anotar(6, f"a) Sharpe corregido {c['sharpe_corregido']:.3f} con {c['variantes']} variantes | "
              f"b) Sharpe {c['sharpe_anual']:.2f} contra {c['sharpe_de_la_suerte']:.2f} de la suerte")

    # 7. Sensibilidad
    c['sensibilidad'] = {n: ganancia(r) for n, r in sensibles.items()}
    peor = min(c['sensibilidad'], key=c['sensibilidad'].get)
    anotar(7, f"ganan {sum(gana_mas(g) for g in c['sensibilidad'].values())} de {len(sensibles)} | "
              f"la peor: {peor}, {c['sensibilidad'][peor]:+,.0f}")

    # 8. Tipo de mercado
    tipos, por_mes = tipo_de_cada_mes(m, lista), np.diff(np.r_[CAPITAL_CARTERA, fin_de_mes])
    c |= {'por_tipo_de_mes': {t: float(por_mes[tipos == t].sum()) for t in ('subida', 'caída', 'lateral')},
          'parada': base.metricas.loc['CUENTA', 'detenido_el']}
    anotar(8, ' | '.join(f'{t}: {g:+,.0f}' for t, g in c['por_tipo_de_mes'].items())
           + (f" | parada por caída: {c['parada'][:10]}" if c['parada'] else ' | sin parada'))

    diferencia = intervalo_diferencia(propios, diarios[COMPARACION.nombre], dias, sorteos)
    aprobadas = {p['numero'] for p in pruebas if p['aprobada']}
    fin_de_anio = capital.groupby(capital.index.year).last()
    informe = {
        'pruebas': pruebas, 'aprobada': len(aprobadas) == len(APRUEBA_SI),
        'decision': decidir(aprobadas, sharpe, sharpe_base, diferencia['limite_inferior']), **c,
        'comparacion': {'ganancia': ganancia(comparacion), 'sharpe_anual': sharpe_base * anual,
                        'diferencia_sharpe_95': diferencia,
                        'caida_maxima_pct': caida_maxima(np.r_[CAPITAL_CARTERA, comparacion.curva['capital']]) * 100},
        'metricas': json.loads(base.metricas.to_json(orient='index'))['CUENTA'],
        'por_anio': dict(zip(map(str, fin_de_anio.index), np.diff(np.r_[CAPITAL_CARTERA, fin_de_anio]).tolist())),
        'huellas': {'mercado': m.huellas[0], **huellas}}
    exigir_cifras(informe)                                      # ninguna, en todo lo que se entrega
    return informe, pd.DataFrame({'principal': capital, 'comparacion': comparacion.curva['capital']})


def cargar_datos(carpeta: Path = CARPETA_DATOS, revisados: dict[str, str] = DATOS_REVISADOS,
                 ronda1_revisada: str = RONDA1_REVISADA) -> Datos:
    """Arma el mercado con lo que dejó descarga_ronda2.py, y carga las velas de la ronda 1.

    Args:
        revisados: huella de cada archivo que se acepta (ver DATOS_REVISADOS).
        ronda1_revisada: huella de las velas de la ronda 1 (ver RONDA1_REVISADA).

    Raises:
        FileNotFoundError: si falta la descarga.
        ValueError: si los datos los armó otra versión del código, si algún
            archivo falta, sobra o no es el que se revisó, si las velas de la
            ronda 1 cambiaron, si BTC y ETH no son iguales en las dos rondas, o
            si hay velas del examen.
    """
    ronda2 = carpeta / 'ronda2'
    if not (ronda2 / 'origen.json').exists():
        raise FileNotFoundError("falta la descarga: corre `python descarga_ronda2.py`")
    origen = json.loads((ronda2 / 'origen.json').read_text(encoding='utf-8'))
    if origen['codigo'] != version_datos():
        raise ValueError("los datos son de otra versión del código: vuelve a correr `python descarga_ronda2.py`")
    huellas = huellas_de_archivos(ronda2)
    if otros := sorted(n for n in huellas.keys() | revisados.keys() if huellas.get(n) != revisados.get(n)):
        raise ValueError(f"estos archivos no son los que se revisaron: {otros}. Pásale este mensaje a Claude")
    ronda1 = agregar_indicadores(cargar_velas_diseno(carpeta))
    if huella_datos(ronda1, ronda1.assign(senal=0))['huella'] != ronda1_revisada:
        raise ValueError("las velas de la ronda 1 no son las que se usaron entonces. Pásale este mensaje a Claude")

    def revisadas():
        for x in leer_monedas(ronda2):
            if x.velas.index[-1] >= INICIO_EXAMEN:
                raise ValueError(f"{x.nombre} trae velas del examen final")
            yield x
    variantes = {(v.entrada, v.salida) for v in [PRINCIPAL, *variantes_de_la_prueba_7()]}
    mercado = armar_mercado(revisadas(), INICIO, FIN, sorted(variantes))
    puestos = tabla_de_puestos(mercado, pd.read_csv(ronda2 / 'listas.csv', parse_dates=['mes']))
    for g in GRANDES:
        if not np.array_equal(ronda1.loc[ronda1['ticker'] == g, 'close'], mercado.cierra[mercado.monedas.index(g)]):
            raise ValueError(f"las velas de {g} no son las mismas que en la ronda 1")
    return Datos(mercado, puestos, ronda1)


# =============================================================================
# UNA SOLA CORRIDA CON LOS DATOS REALES
# =============================================================================

class CorridaRepetidaError(Exception):
    """Ya hay una corrida con los datos reales, o está empezando otra."""


TERMINO = 'La corrida terminó.'


def nombre_de_la_corrida(carpeta: Path, repite: str = '', motivo: str = '') -> str:
    """'ronda2' la primera vez. Las siguientes, 'ronda2_2', 'ronda2_3'...

    Repetir es una decisión de Kaiser, y cada una autoriza una sola corrida: hay
    que decir cuál se repite, que debe ser la última, y por qué. Una corrida que
    se cortó también cuenta, porque pudo mostrar parte del resultado. Y si alguien
    borra sus archivos, todavía la delata el registro.

    Raises:
        CorridaRepetidaError: si ya hubo una corrida y falta esa decisión.
    """
    nombres = [r.stem for r in carpeta.glob('ronda2*') if r.suffix in ('.txt', '.json')]
    numeros = [int(n[len('ronda2_'):] or 1) for n in nombres if re.fullmatch(r'ronda2(_[0-9]+)?', n)]
    k = max([*numeros, int(versiones_corridas() > 0)])
    ultima, nueva = ('' if n == 0 else 'ronda2' if n == 1 else f'ronda2_{n}' for n in (k, k + 1))
    if repite != ultima or (ultima and not motivo.strip()):
        if not ultima:
            raise CorridaRepetidaError("No hay ninguna corrida que repetir")
        acta = carpeta / f'{ultima}.txt'
        estado = ("no tiene su archivo .txt" if not acta.exists()
                  else "terminó" if TERMINO in acta.read_text(encoding='utf-8') else "no terminó")
        raise CorridaRepetidaError(
            f"Las ocho pruebas ya se corrieron, y no se repiten. La última corrida es {ultima}, y {estado}. "
            f"Sus archivos van en {carpeta}.\n"
            f'Repetirla es una decisión de Kaiser, y queda escrita: --con-datos-reales --repetir {ultima} "el motivo"')
    return nueva


@contextmanager
def reservar_corrida(carpeta: Path, repite: str = '', motivo: str = '') -> Iterator[tuple[str, Callable[[str], None]]]:
    """Reserva la corrida antes de calcular nada, y anota en un archivo todo lo que se ve en ella.

    El sistema no deja crear dos veces el mismo archivo: si dos programas empiezan
    a la vez, el segundo se detiene. Cada línea se guarda antes de mostrarse. Si la
    corrida se corta, ahí queda lo que se alcanzó a ver, sin la línea final.

    Args:
        repite, motivo: ver nombre_de_la_corrida.

    Yields:
        (nombre de los archivos de esta corrida, función que anota y muestra una línea).
    """
    nombre = nombre_de_la_corrida(carpeta, repite, motivo)
    try:
        acta = open(carpeta / f'{nombre}.txt', 'x', encoding='utf-8', newline='\n')
    except FileExistsError:
        raise CorridaRepetidaError("Otra corrida empezó al mismo tiempo. Esta no calculó nada") from None

    def escribir(linea: str) -> None:
        acta.write(linea + '\n')
        acta.flush()
        os.fsync(acta.fileno())
        print(linea)
    with acta:
        escribir(f"Corrida {nombre}, empezó el {datetime.now():%Y-%m-%d a las %H:%M:%S}. Python {platform.python_version()}, "
                 f"numpy {np.__version__}, pandas {pd.__version__}")
        if repite:
            escribir(f"Repite la corrida {repite}, por decisión de Kaiser: {motivo.strip()}")
        try:
            yield nombre, escribir
        except BaseException as e:
            escribir(f"SE DETUVO: {type(e).__name__}: {e}")
            raise
        escribir(TERMINO)


def main() -> int:
    opciones = argparse.ArgumentParser(description="Las ocho pruebas de la ronda 2.")
    opciones.add_argument('--con-datos-reales', action='store_true', help="las corre. Una sola vez, después de la auditoría")
    opciones.add_argument('--repetir', nargs=2, metavar=('CORRIDA', 'MOTIVO'), default=('', ''),
                          help="las corre de nuevo, si Kaiser lo decidió")
    pide = opciones.parse_args()
    if not pide.con_datos_reales:
        print("Las ocho pruebas de la ronda 2 se corren una sola vez, después de que ChatGPT audite el motor.\n"
              "Cuando Claude lo indique: python validacion_ronda2.py --con-datos-reales")
        return 1
    if (cuantas := contar_intentos()) < VARIANTES_RONDA1:       # con otro registro no se nota qué ideas ya se probaron
        print(f"registro.db tiene {cuantas} variantes, y en la ronda 1 se probaron {VARIANTES_RONDA1}: no es el del proyecto. "
              "Pásale este mensaje a Claude")
        return 1
    CARPETA_RESULTADOS.mkdir(exist_ok=True)
    try:
        nombre_de_la_corrida(CARPETA_RESULTADOS, *pide.repetir)             # si no se puede, ni siquiera carga los datos
        datos = cargar_datos()
        with reservar_corrida(CARPETA_RESULTADOS, *pide.repetir) as (nombre, escribir):
            escribir("Cantidades en USDT, sobre una cuenta simulada de 20.000.\n\nTENDENCIA CON 30 MONEDAS")
            r, curva = validar(datos, escribir)
            salida = json.dumps(r, ensure_ascii=False, indent=2)
            (CARPETA_RESULTADOS / f'{nombre}.json').write_text(salida, encoding='utf-8')
            curva.resample('1D').last().to_csv(CARPETA_RESULTADOS / f'{nombre}_curva.csv')
            escribir(f"  VEREDICTO: {'APRUEBA LAS OCHO' if r['aprobada'] else 'NO APRUEBA LAS OCHO'} "
                     f"({sum(p['aprobada'] for p in r['pruebas'])} de 8)")
            escribir(f"  FRENTE A BTC Y ETH: {r['decision'].upper()}")
    except CorridaRepetidaError as e:
        print(e)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
