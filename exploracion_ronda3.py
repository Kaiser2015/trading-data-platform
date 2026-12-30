"""
exploracion_ronda3.py — Cómo se ensayaron las reglas propuestas para la ronda 3.

Repite la tabla «Qué tan bien decide» de docs/HIPOTESIS_RONDA3.md. Solo usa
mercados inventados: no lee datos/ ni escribe en registro.db.

No es el programa de la ronda 3. Ese se escribe cuando Kaiser apruebe las
reglas, con sus pruebas, y tendrá que dar lo mismo que este.

Uso (con numba; sin él funciona igual, mucho más lento):
    python exploracion_ronda3.py mucho 4      cuatro mercados de un escenario
    python exploracion_ronda3.py              los siete escenarios (con dos núcleos, unas cuatro horas)

Mide solo la primera pregunta de las reglas, si el modelo ayuda, y una parte de la
segunda: si la cuenta gana dinero y si salta la parada. No compara con BTC y ETH ni
hace las ocho pruebas.
"""
from __future__ import annotations

import inspect
import json
import math
import sys
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

import cartera
from cartera import CostosCartera, Mercado, RiesgoCartera, armar_mercado, mes_de_cada_hora, senales_en_lista, tabla_de_puestos
from descarga import lista_meses
from descarga_ronda2 import PRIMER_MES, PRIMERA_LISTA, ULTIMO_MES
from ensayo_ronda2 import DESDE_EL_INICIO, NACEN, _ondas, mercado_inventado
from monedas import GRANDES, HORA, al_menos, listas_mensuales, resumir_por_dia, separar_monedas
from validacion_ronda2 import FIN, INICIO, es_positivo, gana_mas, intervalo_diferencia, sharpe_de_rendimientos, sortear_meses

try:
    from numba import njit as compilar
except ImportError:                         # funciona igual, pero cada mercado tarda varios minutos
    def compilar(funcion):
        return funcion

# Lo que proponen las reglas
PRINCIPAL = {'corta': 30, 'larga': 90, 'racha': 20, 'freno': 300, 'tope': 5}
VARIANTES = [{'corta': 24}, {'corta': 36}, {'larga': 72}, {'larga': 108}, {'racha': 16}, {'racha': 24}, {'freno': 240},
             {'freno': 360}, {'tope': 4}, {'tope': 6}]
HISTORIA = pd.Timestamp(PRIMER_MES)         # octubre de 2019: desde aquí se miden los datos y se encienden señales
EMPIEZA = pd.Timestamp('2022-01-01')        # las dos cuentas. Antes solo se aprende, con señales desde enero de 2020
MONEDAS_POR_MES = 30
MINIMO_PARA_APRENDER = 200
CIERRES_DE_LA_RACHA = 5                     # con menos, la racha es un dato que falta
GIROS_EXIGIDOS = 0.975
CAMBIOS_EN_LA_HORA = 200                    # solo para informar
EXAMEN = pd.date_range(EMPIEZA, FIN, freq=HORA)
# Sin estas cifras no hay veredicto
NECESARIAS = ('sharpe_sin_notas', 'sharpe_con_notas', 'limite_inferior', 'limite_superior', 'giros_superados',
              'mejora_con_costos')

# Cada escenario: fuerza de las tendencias, de qué depende, desde cuándo la relación es la contraria, qué moneda de otro
# mercado presta sus datos (ninguna, si son los propios), y cuántos mercados se corren. En «sin tendencias» y en los dos con
# datos prestados, lo que ve el modelo no anuncia para dónde va el precio
ESCENARIOS = {'sin tendencias': (0.0, None, None, None, 600), 'otro mercado': (0.027, 1.0, None, 'al azar', 600),
              'épocas': (0.035, 'épocas', None, None, 200), 'se invierte': (0.027, 1.0, '2023-01-01', None, 200),
              'algo': (0.032, 0.5, None, None, 200), 'mucho': (0.027, 1.0, None, None, 200),
              'mismo puesto': (0.027, 1.0, None, 'la del mismo puesto', 600)}
PRIMERA_SEMILLA = 80_000                    # no se usaron para escoger nada
OTRO_MERCADO = 1_000_000                    # se suma a la semilla para el mercado que presta sus datos
CARPETA = Path(__file__).with_name('resultados')


# =============================================================================
# LOS MERCADOS
# =============================================================================

class Fuerza(np.ndarray):
    """Una fuerza distinta por moneda y por hora. mercado_inventado pregunta si hay alguna, y con un arreglo no se podría."""

    def __bool__(self) -> bool:
        return True


class Caso(NamedTuple):
    """Un mercado inventado con todo lo que hace falta para calificar sus señales. La grilla empieza en octubre de 2019.

    Attributes:
        puestos: la lista de cada mes, una fila por mes. Antes de enero de 2020 no hay lista: todo -1.
        senales: las que se encienden con su moneda en la lista (ver cartera.senales_en_lista).
        meses: número de mes de cada hora.
        log_cierre, volumen, encendida: una fila por moneda y una columna por hora. `volumen` son los USDT movidos
            desde el principio hasta esa hora, y `encendida`, si la señal sigue prendida al cierre.
        nace: primera hora de cada moneda.
        venta, resultado: hora de venta de cada señal, o -1 si no se vendió, y su ganancia entre lo que arriesgaba.
        visible: el dato del que depende la fuerza de las tendencias, por moneda y por día, o None si no se ve.
    """
    m: Mercado
    puestos: np.ndarray
    senales: pd.DataFrame
    meses: np.ndarray
    log_cierre: np.ndarray
    volumen: np.ndarray
    encendida: np.ndarray
    nace: np.ndarray
    venta: np.ndarray
    resultado: np.ndarray
    visible: np.ndarray | None

    @property
    def enciende(self) -> np.ndarray:
        return self.senales['enciende'].to_numpy()

    @property
    def bordes(self) -> np.ndarray:
        """La primera hora de cada mes, y al final el número de horas."""
        return np.r_[np.flatnonzero(np.diff(self.meses, prepend=-1)), len(self.meses)]


def inventar(semilla: int, fuerza: float, depende_de: str | float | None,
             cambia: str | None = None) -> tuple[dict[str, pd.DataFrame], np.ndarray | None]:
    """Un mercado y, si lo hay, el dato visible del que depende la fuerza de sus tendencias (una fila por moneda).

    Con 'épocas', la fuerza es igual para todas las monedas y cambia despacio, con
    una memoria de 120 días. Con un número, la fuerza de cada moneda sigue un dato
    con memoria de 60 días, mitad común y mitad propio. El número dice cuánto. Desde
    la fecha `cambia`, si se da, la relación es la contraria.
    """
    dias = len(pd.date_range(HISTORIA, FIN, freq=HORA)) // 24
    if depende_de is None:
        return mercado_inventado(semilla, fuerza), None
    if depende_de == 'épocas':
        g = np.random.default_rng([semilla, 555])
        por_dia, dato = np.clip(1 + 0.9 * _ondas(g, dias + 1, 1, 120, 1.0), 0, None), None
    else:
        g = np.random.default_rng([semilla, 556])
        dato = 0.707 * _ondas(g, dias + 1, 1, 60, 1.0) + 0.707 * _ondas(g, dias + 1, DESDE_EL_INICIO + NACEN, 60, 1.0)
        al_reves = np.arange(dias + 1) >= ((pd.Timestamp(cambia) - HISTORIA).days if cambia else dias + 1)
        por_dia = np.clip(1 + depende_de * np.where(al_reves, -dato, dato), 0, None)
    return mercado_inventado(semilla, (fuerza * por_dia)[:, np.arange(dias * 24) // 24].view(Fuerza)), dato


def preparar(velas: dict[str, pd.DataFrame], visible: np.ndarray | None = None) -> Caso:
    """Arma el mercado, la lista de cada mes y las señales, y averigua cómo terminó cada una."""
    monedas = [x for nombre, v in velas.items() for x in separar_monedas(nombre, v, FIN)]
    meses = [pd.Timestamp(x) for x in lista_meses(PRIMERA_LISTA, ULTIMO_MES)]
    listas = listas_mensuales(resumir_por_dia(monedas), meses, MONEDAS_POR_MES)
    usadas = [x for x in monedas if x.nombre in set(listas['moneda']) | set(GRANDES)]
    m = armar_mercado(usadas, HISTORIA, FIN, [(480, 240)])
    mes, enero = mes_de_cada_hora(m.horas), m.hora(INICIO)
    con_lista = tabla_de_puestos(replace(m, horas=m.horas[enero:]), listas)
    puestos = np.vstack([np.full((mes[enero], con_lista.shape[1]), -1), con_lista])
    volumen = np.cumsum([x.velas['volumen_usdt'].reindex(m.horas).fillna(0).to_numpy() for x in usadas], axis=1)
    log_cierre, encendida = np.log(m.cierra), np.zeros(m.cierra.shape, dtype=bool)
    for x in m.senales[(480, 240)].itertuples():
        encendida[x.moneda, x.enciende:x.apaga] = True
    senales = senales_en_lista(m, (480, 240), puestos)
    if visible is not None:
        visible = visible[[GRANDES.index(n) if n in GRANDES else int(n[1:]) for n in (x.split('.')[0] for x in m.monedas)]]
    return Caso(m, puestos, senales, mes, log_cierre, volumen, encendida, np.isfinite(log_cierre).argmax(axis=1),
                *resultados(m, senales), visible)


# =============================================================================
# LA CUENTA, CON UN RIESGO POR SEÑAL
# =============================================================================

def _motor_con_pesos():
    """El motor de la ronda 2 con una sola expresión cambiada: el riesgo de cada compra se multiplica por su peso."""
    codigo = inspect.getsource(cartera._recorrer).replace('@compilar\n', '')
    for antes, despues in [('antes * por_operacion', 'antes * por_operacion * peso[e]'),
                           ('comision, desde, hasta):', 'comision, desde, hasta, peso):')]:
        assert codigo.count(antes) == 1
        codigo = codigo.replace(antes, despues)
    nombres = dict(vars(cartera))
    exec(codigo, nombres)
    return compilar(nombres['_recorrer'])


_MOTOR = _motor_con_pesos()


def cuenta(m: Mercado, s: pd.DataFrame, peso: np.ndarray, costos: CostosCartera = CostosCartera(),
           riesgo: RiesgoCartera = RiesgoCartera(), desde: int = 0) -> tuple:
    """Como cartera.simular, pero cada señal arriesga su peso por lo normal. Con peso cero no se compra.

    Raises:
        ValueError: si algún peso no es un número desde cero. Sin esta revisión, una nota indefinida borraría su
            señal sin avisar. También si se piden ventas al mínimo de la vela: son de la prueba 1, que aquí no se hace.
    """
    if costos.prob_stop_al_minimo:
        raise ValueError("este programa no ensaya las ventas al mínimo de la prueba 1")
    if not (np.isfinite(peso) & (peso >= 0)).all():
        raise ValueError("hay una señal sin nota")
    s, peso = s[peso > 0], peso[peso > 0]
    return _MOTOR(m.abre, m.minimo, m.cierra, m.opera, m.atr, m.muere, costos.deslizamiento(m.monedas),
                  *(s[c].to_numpy(np.int64) for c in ('moneda', 'enciende', 'apaga')), np.zeros(len(s), dtype=bool), 20_000.0,
                  riesgo.por_operacion, riesgo.total, riesgo.multiplo_atr, riesgo.caida_maxima, costos.comision, desde,
                  len(m.horas), peso)


def diarios(capital: np.ndarray, horas: pd.DatetimeIndex) -> np.ndarray:
    """Rendimiento de cada día de una cuenta de 20.000 USDT.

    Raises:
        ValueError: si las horas no son exactamente las del examen, en orden y sin repetir, o si el capital de alguna
            no es un número.
    """
    if len(capital) != len(horas) or not horas.equals(EXAMEN):
        raise ValueError("a la cuenta le faltan o le sobran horas")
    if not np.isfinite(capital).all():
        raise ValueError("la cuenta tiene un capital indefinido")
    cierres = np.r_[20_000, capital[23::24]]
    return cierres[1:] / cierres[:-1] - 1


def sharpe(rendimientos: np.ndarray) -> float:
    """Sharpe anual, con las mismas protecciones de la ronda 2 (ver validacion_ronda2.sharpe_de_rendimientos)."""
    x = sharpe_de_rendimientos(rendimientos) * 365 ** 0.5
    if not np.isfinite(x):
        raise ValueError("una cuenta se movió sin variar: su Sharpe no existe")
    return x


def resultados(m: Mercado, s: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Hora de venta y resultado de cada señal (ganancia entre lo que arriesgaba), como si se operara sola.

    Una señal que no se vendió antes del final, o que no se pudo comprar, lleva -1 y NaN.
    """
    # Tan pequeña que ninguna le quita espacio a otra
    sola = RiesgoCartera(por_operacion=1e-9, total=1.0, caida_maxima=1.0)
    _, _, _, venta, _, cantidad, riesgo, _, pagado, recibido, comisiones, _ = cuenta(m, s, np.ones(len(s)), riesgo=sola)
    ganancia = cantidad * (np.nan_to_num(recibido) - np.nan_to_num(pagado)) - comisiones
    return venta, np.where(venta >= 0, ganancia / np.where(riesgo > 0, riesgo, 1), np.nan)


# =============================================================================
# LOS SIETE DATOS Y LAS NOTAS
# =============================================================================

def siete_datos(c: Caso, moneda: np.ndarray, hora: np.ndarray, corta: int, larga: int, racha: int, tope: float,
                **_) -> np.ndarray:
    """Una fila por cada (moneda, hora) y una columna por dato, en el orden de las reglas. Solo mira lo que ya pasó.

    Un dato que falta es NaN. Uno infinito detiene el programa.
    """
    dias = (hora - c.nace[moneda]) // 24                    # días completos de historia de cada moneda
    atras = np.arange(max(larga, corta + 1) + 1)            # hoy, hace un día, hace dos…
    horas = hora[:, None] - 24 * atras

    def ultimos(tabla: np.ndarray, cuantos: np.ndarray, desde: int = 0) -> np.ndarray:
        """Deja `cuantos` valores de cada fila a partir del número `desde`, y borra los demás."""
        j = np.arange(tabla.shape[1])
        return np.where((j >= desde) & (j < desde + cuantos[:, None]), tabla, np.nan)

    def impulso(k: np.ndarray, cuantos: int) -> np.ndarray:
        """Cuánto subió la moneda k en los últimos días, medido en días normales de esa moneda."""
        tiene = (hora - c.nace[k]) // 24
        precio, tramo = c.log_cierre[k[:, None], horas], np.minimum(cuantos, tiene)
        s = np.nanstd(ultimos(precio[:, :-1] - precio[:, 1:], np.minimum(corta, tiene)), axis=1, ddof=1)
        return (precio[:, 0] - precio[np.arange(len(k)), tramo]) / (s * tramo ** 0.5)

    lista = c.puestos[c.meses[hora]]
    prendidas = np.where(lista >= 0, c.encendida[lista, hora[:, None]], np.nan)
    relativo = ultimos(c.m.atr[moneda[:, None], horas] / c.m.cierra[moneda[:, None], horas], np.minimum(larga, dias))
    hasta = c.volumen[moneda[:, None], horas]
    tramos = hasta[:, :-1] - hasta[:, 1:]                   # USDT movidos en cada tramo de 24 horas
    normal = np.nanmedian(ultimos(tramos, np.minimum(corta, dias - 1), desde=1), axis=1)

    cierre_op = np.where(c.venta >= 0, c.venta, np.iinfo(np.int64).max)
    orden = np.argsort(cierre_op, kind='stable')            # si dos cierran a la vez, va primero la que se encendió primero
    pasados, cuantas = np.clip(c.resultado[orden], -2, tope), np.searchsorted(cierre_op[orden], hora)
    de_la_racha = [pasados[max(0, n - racha):n].mean() if n >= CIERRES_DE_LA_RACHA else np.nan for n in cuantas]

    with np.errstate(divide='ignore', invalid='ignore'):
        datos = np.column_stack([
            impulso(moneda, corta), impulso(moneda, larga), impulso(np.full(len(moneda), c.m.monedas.index('BTC')), corta),
            np.nanmean(prendidas, axis=1), np.log(relativo[:, 0] / np.nanmedian(relativo, axis=1)),
            np.log((tramos[:, 0] + 1) / (normal + 1)), de_la_racha])
    if c.visible is not None:                               # el dato que sí sirve ocupa el lugar del volumen
        datos[:, 5] = c.visible[moneda, hora // 24]
    if np.isinf(datos).any():
        raise ValueError("hay un dato infinito")
    return datos


def poner_notas(datos: np.ndarray, resultado: np.ndarray, venta: np.ndarray, enciende: np.ndarray, bordes: np.ndarray,
                primero: int, freno: float, tope: float, **_) -> np.ndarray:
    """Nota de 0 a 1 de cada señal. Cada mes aprende otra vez, solo de operaciones que ya se cerraron.

    Una señal a la que le falta un dato no sirve para aprender, y su nota es 0,5.

    Args:
        bordes: ver Caso.bordes.
        primero: número del primer mes que se califica.

    Raises:
        ValueError: si un mes tiene menos ejemplos que MINIMO_PARA_APRENDER, o si una operación cerrada no tiene resultado.
    """
    if not np.isfinite(resultado[venta >= 0]).all():
        raise ValueError("hay una operación cerrada sin resultado")
    completa, y = np.isfinite(datos).all(axis=1), np.clip(resultado, -2, tope)
    nota = np.full(len(y), 0.5)
    for a, b in zip(bordes[primero:-1], bordes[primero + 1:]):
        aprende = completa & (venta >= 0) & (venta < a)
        califica = completa & (enciende >= a) & (enciende < b)
        if aprende.sum() < MINIMO_PARA_APRENDER:
            raise ValueError(f"solo hay {aprende.sum()} ejemplos para aprender")
        vistos = datos[aprende]
        cambia = vistos.max(axis=0) > vistos.min(axis=0)    # un dato que fue siempre igual no suma ni resta ese mes
        media, desviacion = vistos.mean(axis=0), np.where(cambia, vistos.std(axis=0), 1)
        z, nuevas = (np.where(cambia, np.clip((datos[f] - media) / desviacion, -3, 3), 0) for f in (aprende, califica))
        puntos = np.linalg.solve(z.T @ z + freno * np.eye(z.shape[1]), z.T @ (y[aprende] - y[aprende].mean()))
        pasados, nuevos = np.sort(z @ puntos), nuevas @ puntos
        # La parte de los pronósticos pasados que son menores, más la mitad de los iguales
        nota[califica] = (np.searchsorted(pasados, nuevos) + np.searchsorted(pasados, nuevos, 'right')) / (2 * len(z))
    return nota


def primer_mes(c: Caso) -> int:
    """Número del primer mes que se califica."""
    return int(c.meses[c.m.hora(EMPIEZA)])


def monedas_en(c: Caso, otro: Caso, azar: int | None = None) -> np.ndarray:
    """En qué moneda de `otro` se miden los datos de cada señal de `c`.

    Con `azar`, una semilla, cada mes se sortea qué puesto de la lista de `otro` le
    presta sus datos a cada puesto de la lista de `c`. Así nada de los datos dice qué
    moneda era ni en qué puesto estaba. Sin `azar` presta la del mismo puesto, y eso
    sí deja una pista: BTC y ETH casi siempre van de primeros en las dos listas.

    Si esa moneda ya no opera a la hora de la señal, presta la siguiente que siga viva,
    en el orden del sorteo o de la lista. Después de la última sigue la primera.

    Raises:
        ValueError: si alguna lista de `otro` desde enero de 2020 no tiene 30 monedas distintas, aunque ese mes no haya
            señales, o si a la hora de una señal no queda ninguna viva.
    """
    if otro is c:
        return c.senales['moneda'].to_numpy()
    listas = np.sort(otro.puestos[otro.meses[otro.m.hora(INICIO)]:], axis=1)
    if listas.shape[1] != MONEDAS_POR_MES or (listas < 0).any() or (np.diff(listas, axis=1) == 0).any():
        raise ValueError("al otro mercado le faltan monedas en alguna lista")
    cuantos_meses, cuantas = otro.puestos.shape
    parejas = np.tile(np.arange(cuantas), (cuantos_meses, 1))
    if azar is not None:
        parejas = np.random.default_rng([azar, 557]).permuted(parejas, axis=1)
    elegidas = []
    for puesto, hora in zip(c.senales['puesto'], c.enciende):
        mes = otro.meses[hora]
        candidatas = otro.puestos[mes][np.roll(parejas[mes], -puesto)]
        vivas = candidatas[otro.m.muere[candidatas] > hora]
        if not len(vivas):
            raise ValueError("al otro mercado no le queda ninguna moneda viva")
        elegidas.append(vivas[0])
    return np.array(elegidas)


def datos_de(c: Caso, otro: Caso, numeros: dict, azar: int | None = None) -> np.ndarray:
    """Los siete datos de cada señal de `c`, medidos en `otro` a la misma hora (ver monedas_en).

    Si `otro` es otro mercado, los datos cambian como cambian los de verdad y no usan nada posterior a la señal.
    """
    return siete_datos(otro, monedas_en(c, otro, azar), c.enciende, **numeros)


# =============================================================================
# LAS COMPARACIONES
# =============================================================================

def distancias(cuantas: int) -> range:
    """Todas las distancias a las que se corren las notas, menos el 5 % de cada extremo."""
    return range(math.ceil(cuantas * 0.05), int(cuantas * 0.95) + 1)


def tercios(valor: np.ndarray, resultado: np.ndarray) -> list[float | None]:
    """Ganancia media del tercio de señales con el valor más bajo, del intermedio y del más alto.

    Las señales con el mismo valor cuentan todas con la ganancia media de su grupo:
    así el orden de llegada no inventa una diferencia. Con menos de tres señales
    cerradas no se puede medir, y los tres son None.
    """
    cerradas = np.isfinite(resultado)
    if cerradas.sum() < 3:
        return [None] * 3
    valor, resultado = valor[cerradas], resultado[cerradas]
    _, grupo, cuantas = np.unique(valor, return_inverse=True, return_counts=True)
    media = (np.bincount(grupo, resultado) / cuantas)[grupo]
    return [float(x.mean()) for x in np.array_split(media[np.argsort(valor, kind='stable')], 3)]


def aciertos_superados(nota: np.ndarray, resultado: np.ndarray) -> float | None:
    """En qué parte de los giros la nota y el resultado van menos juntos que en su lugar. Solo para informar.

    Cada señal conserva su propia ganancia. La de las empatadas solo se promedia en los tercios.
    """
    nota, resultado = nota[np.isfinite(resultado)], resultado[np.isfinite(resultado)]
    if len(nota) < 3:
        return None
    a, b = nota - nota.mean(), resultado - resultado.mean()
    return float(np.mean([a @ b > np.roll(a, k) @ b for k in distancias(len(a))]))


def sin_los_mejores_meses(nueva: np.ndarray, base: np.ndarray, cuantos: int = 3) -> float:
    """Diferencia de Sharpe sin los meses en que la cuenta con notas le sacó más ventaja a la otra. Solo para informar."""
    dias = EXAMEN[::24]
    mes = np.asarray(dias.year * 12 + dias.month)
    mejores = pd.Series(nueva - base).groupby(mes).sum().nlargest(cuantos).index
    quedan = ~np.isin(mes, mejores)
    return sharpe(nueva[quedan]) - sharpe(base[quedan])


def girar_por_hora(nota: np.ndarray, enciende: np.ndarray) -> Iterator[np.ndarray]:
    """Como los giros, pero las señales de una misma hora se mueven juntas: su nota media pasa a otra hora.

    Cada señal conserva su diferencia con la media de su hora. Va de tres en tres
    distancias, porque da casi lo mismo que los giros y solo informa.
    """
    _, grupo, cuantas = np.unique(enciende, return_inverse=True, return_counts=True)
    media = np.bincount(grupo, nota) / cuantas
    for k in distancias(len(media))[::3]:
        yield np.clip(np.roll(media, k)[grupo] + nota - media[grupo], 0, 1)


def cambiar_en_la_hora(nota: np.ndarray, enciende: np.ndarray) -> Iterator[np.ndarray]:
    """Las notas de las señales que se encendieron a la misma hora, repartidas entre ellas al azar. Solo informa.

    Dice si el modelo distingue una moneda de otra, y no solo un momento de otro.
    """
    g, orden = np.random.default_rng(0), np.argsort(enciende, kind='stable')
    for _ in range(CAMBIOS_EN_LA_HORA):
        otra = np.empty_like(nota)
        otra[orden] = nota[np.lexsort((g.random(len(nota)), enciende))]
        yield otra


# =============================================================================
# LA DECISIÓN
# =============================================================================

def decidir(r: dict) -> str:
    """Los tres resultados de la primera pregunta: si el modelo ayuda (ver «Cómo se decide» en las reglas).

    Raises:
        ValueError: si alguna de las cifras NECESARIAS no es un número, o si el de variantes no puede ser. Un cálculo que
            falla no es un veredicto.
    """
    indefinidas = [k for k in NECESARIAS if not math.isfinite(r[k])]
    if indefinidas:
        raise ValueError(f"no hay veredicto: sin un valor definido para {', '.join(indefinidas)}")
    if r['variantes_que_mejoran'] not in range(len(VARIANTES) + 1):
        raise ValueError(f"no hay veredicto: no pueden mejorar {r['variantes_que_mejoran']} variantes")
    if not es_positivo(r['sharpe_con_notas'] - r['sharpe_sin_notas']):
        return 'no mejora'
    demostrada = (es_positivo(r['limite_inferior']) and al_menos(r['giros_superados'], GIROS_EXIGIDOS)
                  and es_positivo(r['mejora_con_costos']) and r['variantes_que_mejoran'] == len(VARIANTES))
    return 'mejora demostrada' if demostrada else 'mejora sin demostrar'


def gana_dinero(r: dict) -> bool:
    """La parte de la segunda pregunta que se mide aquí: ganar con los dos niveles de costos, sin que salte la parada.

    Raises:
        ValueError: si alguna de las dos ganancias no es un número.
    """
    if not (math.isfinite(r['ganancia']) and math.isfinite(r['ganancia_con_costos'])):
        raise ValueError("no se sabe cuánto ganó la cuenta")
    return bool(gana_mas(r['ganancia']) and gana_mas(r['ganancia_con_costos'])) and not (r['parada'] or r['parada_con_costos'])


class Corrida(NamedTuple):
    """Una cuenta de principio a fin.

    Attributes:
        rendimientos: uno por día.
        ganancia: en USDT.
        concedido: suma de lo que planeaba perder cada compra, como parte del capital que había. El tope de la cartera
            lo puede dejar por debajo de lo que pedían las notas.
        parada: si la caída llegó al límite y la cuenta se detuvo.
    """
    rendimientos: np.ndarray
    ganancia: float
    concedido: float
    parada: bool

    @property
    def sharpe(self) -> float:
        return sharpe(self.rendimientos)


def ensayar(escenario: str, semilla: int) -> dict:
    """Aplica a un mercado inventado todo lo que decide la primera pregunta, y mide lo que solo se informa."""
    fuerza, depende_de, cambia, presta, _ = ESCENARIOS[escenario]
    c = preparar(*inventar(semilla, fuerza, depende_de, cambia))
    fuente = preparar(*inventar(semilla + OTRO_MERCADO, fuerza, depende_de, cambia)) if presta else c
    azar, primero = semilla if presta == 'al azar' else None, primer_mes(c)
    desde, examen = c.bordes[primero], np.flatnonzero(c.enciende >= c.bordes[primero])

    def calificar(**cambio) -> tuple[np.ndarray, np.ndarray]:
        """Los datos de todas las señales y la nota de las del examen."""
        numeros = PRINCIPAL | cambio
        datos = datos_de(c, fuente, numeros, azar)
        return datos, poner_notas(datos, c.resultado, c.venta, c.enciende, c.bordes, primero, **numeros)[examen]

    def corre(nota: np.ndarray, costos: CostosCartera = CostosCartera()) -> Corrida:
        """La cuenta con esas notas. Una de 0,5 arriesga lo normal."""
        peso = np.zeros(len(c.senales))                         # antes de enero de 2022 no se opera
        peso[examen] = 2 * nota
        capital, _, compra, _, _, _, riesgo, *_, parada = cuenta(c.m, c.senales, peso, costos, desde=desde)
        hechas = compra >= 0
        return Corrida(diarios(capital, c.m.horas[desde:]), float(capital[-1] - 20_000),
                       float((riesgo[hechas] / capital[compra[hechas] - 1 - desde]).sum()), bool(parada >= 0))

    (datos, nota), caros = calificar(), CostosCartera().por(1.5)
    normal = np.full(len(nota), 0.5)
    sin, con, sin_caros, con_caros = corre(normal), corre(nota), corre(normal, caros), corre(nota, caros)
    diferencia = intervalo_diferencia(con.rendimientos, sin.rendimientos, EXAMEN[::24],
                                      sortear_meses(len(c.bordes) - 1 - primero))
    moneda, enciende, ganado = c.senales['moneda'].to_numpy()[examen], c.enciende[examen], c.resultado[examen]
    limitado, cerradas = np.clip(ganado, -2, PRINCIPAL['tope']), (c.venta >= 0) & (c.venta < desde)
    # Las mismas señales, ordenadas por el dato del que de verdad depende la fuerza de su mercado
    segun_el_dato = [None] * 3 if c.visible is None else tercios(c.visible[moneda, enciende // 24], ganado)

    def superados(otras: Iterable[np.ndarray]) -> float:
        """Qué parte de esas otras notas da un Sharpe menor que las del modelo."""
        return float(np.mean([es_positivo(con.sharpe - corre(x).sharpe) for x in otras]))
    r = {'escenario': escenario, 'semilla': semilla, 'sharpe_sin_notas': sin.sharpe, 'sharpe_con_notas': con.sharpe,
         'limite_inferior': diferencia['limite_inferior'], 'limite_superior': diferencia['intervalo'][1],
         'giros_superados': superados(np.roll(nota, k) for k in distancias(len(nota))),
         'mejora_con_costos': con_caros.sharpe - sin_caros.sharpe,
         'variantes_que_mejoran': sum(es_positivo(corre(calificar(**v)[1]).sharpe - sin.sharpe) for v in VARIANTES),
         'ganancia': con.ganancia, 'ganancia_con_costos': con_caros.ganancia,
         'parada': con.parada, 'parada_con_costos': con_caros.parada,
         'riesgo_pedido': float(2 * nota.mean()), 'riesgo_concedido': con.concedido / sin.concedido,
         'mejora_sin_tres_meses': sin_los_mejores_meses(con.rendimientos, sin.rendimientos),
         **dict(zip(('tercio_bajo', 'tercio_medio', 'tercio_alto'), tercios(nota, limitado))),
         'aciertos_superados': aciertos_superados(nota, limitado),
         'giros_por_hora_superados': superados(girar_por_hora(nota, enciende)),
         'cambios_en_la_hora_superados': superados(cambiar_en_la_hora(nota, enciende)),
         **dict(zip(('dato_bajo', 'dato_medio', 'dato_alto'), segun_el_dato)),
         'cerradas_en_2022': int(cerradas.sum()), 'ejemplos_en_2022': int((cerradas & np.isfinite(datos).all(axis=1)).sum()),
         'senales': len(nota)}
    return r | {'decision': decidir(r)}


def guardar(filas: list[dict]) -> None:
    """Una fila por mercado, con todas las cifras de cada número. Una cifra indefinida detiene el programa."""
    texto = ',\n'.join(json.dumps(f, ensure_ascii=False, allow_nan=False) for f in filas)
    (CARPETA / 'exploracion_ronda3.json').write_text(f'[\n{texto}\n]\n', encoding='utf-8', newline='\n')


def main() -> int:
    elegidos, filas = sys.argv[1:2] or list(ESCENARIOS), []
    with ProcessPoolExecutor() as grupo:
        for escenario in elegidos:
            cuantos = int(sys.argv[2]) if len(sys.argv) > 2 else ESCENARIOS[escenario][-1]
            suyas = list(grupo.map(partial(ensayar, escenario), range(PRIMERA_SEMILLA, PRIMERA_SEMILLA + cuantos)))
            filas += suyas
            entran = sum(gana_dinero(f) for f in suyas if f['decision'] == 'mejora demostrada')
            print(f"{escenario}: {pd.Series([f['decision'] for f in suyas]).value_counts().to_dict()}. "
                  f"Demostradas que además ganan dinero: {entran}", flush=True)
            if len(sys.argv) == 1:                              # se guarda después de cada escenario
                guardar(filas)
    return 0


if __name__ == '__main__':
    sys.exit(main())
