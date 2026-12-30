"""
modelo_ronda3.py — Módulo 19: un modelo que califica las señales.

Aplica las reglas aprobadas en docs/HIPOTESIS_RONDA3.md, sobre todo «Las cuentas,
con detalle». De cada señal mide siete datos que ya se conocen a esa hora. El día 1
de cada mes aprende otra vez, solo de las operaciones que ya se cerraron, y con eso
le pone a cada señal del mes una nota de 0 a 100.

Aquí no se decide nada ni se corre la cuenta: eso está en validacion_ronda3.py.
Está escrito aparte de exploracion_ronda3.py, el programa con que se ensayaron las
reglas, y tiene que dar lo mismo.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, fields, replace

import numpy as np
import pandas as pd

from cartera import (Mercado, RiesgoCartera, armar_mercado, mes_de_cada_hora, senales_en_lista, simular,
                     tabla_de_puestos)
from descarga import INICIO_EXAMEN
from descarga_ronda2 import PRIMER_MES, PRIMERA_LISTA
from monedas import GRANDES, HORA, Moneda

HISTORIA = pd.Timestamp(PRIMER_MES)         # octubre de 2019: desde aquí hay velas para medir los datos
APRENDE = pd.Timestamp(PRIMERA_LISTA)       # enero de 2020: desde aquí cuentan las señales
EMPIEZA = pd.Timestamp('2022-01-01')        # desde aquí se califican
FIN = INICIO_EXAMEN - HORA                  # última hora de noviembre de 2025
SENAL = (480, 240)                          # la de la ronda 2: velas para entrar y para salir
MONEDAS_POR_MES = 30

PERDIDA_AL_APRENDER = -2.0                  # el resultado de una operación se limita entre esto y el tope
CIERRES_PARA_LA_RACHA = 5                   # con menos, el dato falta
MINIMO_DE_EJEMPLOS = 200                    # con menos, un mes detiene el programa
LIMITE_DE_UN_DATO = 3.0                     # ya ajustado, en desviaciones
NOTA_SIN_DATOS = 50.0
DATOS = ('impulso corto', 'impulso largo', 'impulso de BTC', 'amplitud', 'volatilidad', 'volumen', 'racha')

# Un riesgo tan pequeño que ninguna operación le quita espacio a otra: es como si cada una fuera sola
SOLAS = RiesgoCartera(por_operacion=1e-9, total=1.0, caida_maxima=1.0)


@dataclass(frozen=True)
class Numeros:
    """Los números que se escogieron. Los que trae son los de la versión principal.

    Attributes:
        corta: días del impulso corto, del de BTC y del volumen.
        larga: días del impulso largo y de la volatilidad.
        racha: operaciones cerradas que mira la racha.
        freno: a cuántas señales sin información equivale el freno.
        tope: ganancia máxima al aprender, en veces el riesgo.
    """
    corta: int = 30
    larga: int = 90
    racha: int = 20
    freno: int = 300
    tope: int = 5


PRINCIPAL = Numeros()


def variantes_del_modelo() -> dict[str, Numeros]:
    """Cada número 20 % abajo y arriba, de a uno. Diez en total."""
    return {f'{f.name} {valor}': replace(PRINCIPAL, **{f.name: valor})
            for f in fields(Numeros) for valor in (round(f.default * 0.8), round(f.default * 1.2))}


# =============================================================================
# LO QUE HACE FALTA PARA CALIFICAR
# =============================================================================

@dataclass(frozen=True)
class Historia:
    """Un mercado con todo lo que usan los siete datos. La grilla empieza en octubre de 2019.

    Attributes:
        mercado: precios, ATR y señales de las monedas que entraron alguna vez en una lista.
        puestos: la lista de cada mes, una fila por mes. En los tres de 2019 no hay lista: todo -1.
        meses: número de mes de cada hora, desde 0.
        senales: las que se encienden con su moneda en la lista, desde enero de 2020 y en orden de llegada: moneda,
            enciende, apaga y puesto. Además, cómo le fue a cada una por su cuenta (ver como_si_fueran_solas): compra,
            venta y resultado.
        nace: primera hora de cada moneda.
        encendida: si la señal de cada moneda queda prendida al cierre de cada hora.
        volumen: USDT movidos en cada hora. Una fila por moneda.
    """
    mercado: Mercado
    puestos: np.ndarray
    meses: np.ndarray
    senales: pd.DataFrame
    nace: np.ndarray = field(repr=False)
    encendida: np.ndarray = field(repr=False)
    volumen: np.ndarray = field(repr=False)

    @property
    def empieza(self) -> int:
        """La hora en que empiezan las cuentas: el 1 de enero de 2022 a las 00:00."""
        return self.mercado.hora(EMPIEZA)

    @property
    def del_examen(self) -> np.ndarray:
        """Cuáles señales se califican: las que se encienden desde esa hora."""
        return (self.senales['enciende'] >= self.empieza).to_numpy()


def armar_historia(monedas: Iterable[Moneda], listas: pd.DataFrame) -> Historia:
    """Junta en una grilla todo lo que hace falta para calificar las señales de un mercado.

    Args:
        monedas: se recorren una sola vez, para no tenerlas todas en memoria.
        listas: mes, puesto (desde 1) y moneda, desde enero de 2020. Los puestos que pasan de 30 no se usan.
    """
    listas = listas[listas['puesto'] <= MONEDAS_POR_MES]
    usadas, horas, volumen = {*listas['moneda'], *GRANDES}, pd.date_range(HISTORIA, FIN, freq=HORA), []

    def de_la_lista() -> Iterator[Moneda]:
        for x in monedas:
            if x.nombre in usadas:
                # La descarga guarda el volumen con pocos decimales (float32). Se pasa a los de siempre antes de sumar
                volumen.append(x.velas['volumen_usdt'].astype('float64').reindex(horas).fillna(0.0).to_numpy())
                yield x
    m = armar_mercado(de_la_lista(), HISTORIA, FIN, [SENAL])
    meses, enero = mes_de_cada_hora(m.horas), m.hora(APRENDE)
    con_lista = tabla_de_puestos(replace(m, horas=m.horas[enero:]), listas)
    puestos = np.vstack([np.full((meses[enero], con_lista.shape[1]), -1, dtype=np.int64), con_lista])

    encendida = np.zeros(m.cierra.shape, dtype=bool)
    for moneda, enciende, apaga in m.senales[SENAL][['moneda', 'enciende', 'apaga']].itertuples(index=False):
        encendida[moneda, enciende:apaga] = True
    senales = senales_en_lista(m, SENAL, puestos)
    return Historia(m, puestos, meses, senales.join(como_si_fueran_solas(m, senales)),
                    np.isfinite(m.cierra).argmax(axis=1), encendida, np.array(volumen))


def como_si_fueran_solas(m: Mercado, senales: pd.DataFrame) -> pd.DataFrame:
    """Cómo le fue a cada señal si se operaba sola, con los costos normales.

    Returns:
        compra y venta, las horas, o -1 si no se compró o no se vendió; y resultado, su ganancia con costos entre lo que
        planeaba arriesgar. Sin vender no hay resultado: queda indefinido.
    """
    _, _, compra, venta, _, cantidad, riesgo, _, pagado, recibido, comisiones, _ = simular(m, senales, riesgo=SOLAS)
    vendida = venta >= 0
    resultado = np.full(len(senales), np.nan)
    resultado[vendida] = (cantidad * (recibido - pagado) - comisiones)[vendida] / riesgo[vendida]
    return pd.DataFrame({'compra': compra, 'venta': venta, 'resultado': resultado}, index=senales.index)


# =============================================================================
# LOS SIETE DATOS
# =============================================================================

def _cada_dia(t: int, cuantos: int) -> np.ndarray:
    """La hora t, la misma hora de ayer, la de anteayer… `cuantos` en total."""
    return t - 24 * np.arange(cuantos)


def _impulso(h: Historia, k: int, t: int, dias: int, corta: int) -> float:
    """Cuánto subió la moneda k en los últimos `dias`, medido en días normales de esa moneda.

    Un día normal es la desviación de los últimos `corta` cambios diarios. Si la
    moneda no tiene tantos días, se usan los que haya, en todo.
    """
    tiene = (t - h.nace[k]) // 24
    dias, corta = min(dias, tiene), min(corta, tiene)
    precio = np.log(h.mercado.cierra[k, _cada_dia(t, max(dias, corta) + 1)])
    normal = np.std(precio[:corta] - precio[1:corta + 1], ddof=1)
    return (precio[0] - precio[dias]) / (normal * np.sqrt(dias))


def _amplitud(h: Historia, t: int) -> float:
    """Qué parte de las monedas de la lista del mes tiene su señal encendida al cierre de t."""
    lista = h.puestos[h.meses[t]]
    return h.encendida[lista[lista >= 0], t].mean()


def _volatilidad(h: Historia, k: int, t: int, larga: int) -> float:
    """Cuánto se mueve la moneda ahora, frente a la mediana de los últimos `larga` días, contando hoy."""
    horas = _cada_dia(t, min(larga, (t - h.nace[k]) // 24))
    v = h.mercado.atr[k, horas] / h.mercado.cierra[k, horas]
    return np.log(v[0] / np.median(v[~np.isnan(v)]))            # los primeros días de una moneda no tienen ATR


def _volumen(h: Historia, k: int, t: int, corta: int) -> float:
    """Los USDT movidos en 24 horas, frente a la mediana de los `corta` tramos anteriores, sin contar el de t."""
    tramos = min(corta + 1, (t - h.nace[k]) // 24)
    movido = h.volumen[k, t + 1 - 24 * tramos:t + 1].reshape(tramos, 24).sum(axis=1)       # del más viejo al de t
    return np.log((movido[-1] + 1) / (np.median(movido[:-1]) + 1))


def siete_datos(h: Historia, n: Numeros = PRINCIPAL, moneda: np.ndarray | None = None,
                hora: np.ndarray | None = None) -> np.ndarray:
    """Los siete datos de cada señal, en el orden de DATOS. Solo miran lo que ya pasó a la hora de la señal.

    Un dato que falta queda indefinido. Solo se espera con la racha, en las
    primeras semanas de 2020.

    Args:
        moneda, hora: dónde y cuándo se miden. Si no se dicen, en cada señal de `h`. El ensayo los usa para medir en otro
            mercado.

    Raises:
        ValueError: si algún dato da infinito.
    """
    moneda = h.senales['moneda'].to_numpy() if moneda is None else moneda
    hora = h.senales['enciende'].to_numpy() if hora is None else hora
    btc = h.mercado.monedas.index('BTC')
    # Por hora de cierre. Si dos cierran a la vez, primero la que se encendió primero, y después la de mejor puesto
    cerradas = h.senales[h.senales['venta'] >= 0].sort_values(['venta', 'enciende', 'puesto'])
    cierres = cerradas['venta'].to_numpy()
    limitados = cerradas['resultado'].clip(PERDIDA_AL_APRENDER, n.tope).to_numpy()

    def racha(t: int) -> float:
        ultimas = limitados[:np.searchsorted(cierres, t)][-n.racha:]        # una que cierra en la hora t no cuenta
        return ultimas.mean() if len(ultimas) >= CIERRES_PARA_LA_RACHA else np.nan

    with np.errstate(divide='ignore', invalid='ignore'):        # lo infinito se revisa abajo
        datos = np.array([[_impulso(h, k, t, n.corta, n.corta), _impulso(h, k, t, n.larga, n.corta),
                           _impulso(h, btc, t, n.corta, n.corta), _amplitud(h, t), _volatilidad(h, k, t, n.larga),
                           _volumen(h, k, t, n.corta), racha(t)] for k, t in zip(moneda, hora)])
    exigir_datos_finitos(h, datos, moneda, hora)
    return datos


def exigir_datos_finitos(h: Historia, datos: np.ndarray, moneda: np.ndarray, hora: np.ndarray) -> None:
    """Se detiene si un dato da infinito. Dice cuál y en qué señal, sin mostrar ninguna cifra."""
    if (malos := np.argwhere(np.isinf(datos))).size:
        fila, cual = malos[0]
        raise ValueError(f"el dato «{DATOS[cual]}» es infinito en {h.mercado.monedas[moneda[fila]]}, "
                         f"{h.mercado.horas[hora[fila]]:%Y-%m-%d %H:%M} (hay {len(malos)} así)")


# =============================================================================
# APRENDER Y CALIFICAR
# =============================================================================

def tercios(valor: np.ndarray, ganado: np.ndarray) -> list[float] | None:
    """Ganancia media del tercio de señales con el valor más bajo, del intermedio y del más alto.

    Las que tienen el mismo valor cuentan todas con la ganancia media de su grupo,
    para que el orden de llegada no invente una diferencia. Las que no tienen
    ganancia no cuentan. Con menos de tres no se puede medir: da None.
    """
    t = pd.DataFrame({'valor': valor, 'ganado': ganado}).dropna(subset='ganado')
    if len(t) < 3:
        return None
    t['ganado'] = t.groupby('valor')['ganado'].transform('mean')
    en_orden = t.sort_values('valor', kind='stable')['ganado'].to_numpy()
    return [float(x.mean()) for x in np.array_split(en_orden, 3)]


@dataclass(frozen=True)
class Modelo:
    """Lo que se aprende el día 1 de un mes.

    Attributes:
        centro, ancho: media y desviación de cada dato en las señales con que se aprendió.
        fijo: datos que valieron lo mismo en todas. Ese mes no cuentan.
        puntos: cuánto suma cada dato por cada desviación que se aleja de su media.
        pasados: el pronóstico de las señales con que se aprendió.
    """
    centro: np.ndarray
    ancho: np.ndarray
    fijo: np.ndarray
    puntos: np.ndarray
    pasados: np.ndarray

    def ajustar(self, datos: np.ndarray) -> np.ndarray:
        """Los datos en desviaciones, entre -3 y 3."""
        z = (datos - self.centro) / np.where(self.fijo, 1, self.ancho)
        return np.where(self.fijo, 0, z.clip(-LIMITE_DE_UN_DATO, LIMITE_DE_UN_DATO))

    def nota(self, datos: np.ndarray) -> np.ndarray:
        """De 0 a 100: la parte de los pronósticos pasados que son menores, más la mitad de los que son iguales."""
        nuevo = (self.ajustar(datos) @ self.puntos)[:, None]
        return 100 * ((self.pasados < nuevo).sum(axis=1) + (self.pasados == nuevo).sum(axis=1) / 2) / len(self.pasados)


def aprender(datos: np.ndarray, y: np.ndarray, freno: float) -> Modelo:
    """Regresión lineal con freno: cuántos puntos da cada dato, según cómo terminaron las señales pasadas.

    Args:
        datos: una fila por señal, sin ninguno que falte.
        y: el resultado de cada una, ya limitado.
    """
    # La desviación de un dato que no cambia puede salir 1e-17 y no cero: por eso se comparan sus extremos
    fijo = datos.max(axis=0) == datos.min(axis=0)
    modelo = Modelo(datos.mean(axis=0), datos.std(axis=0), fijo, np.zeros(datos.shape[1]), np.empty(0))
    z = modelo.ajustar(datos)
    puntos = np.linalg.solve(z.T @ z + freno * np.eye(z.shape[1]), z.T @ (y - y.mean()))
    return replace(modelo, puntos=puntos, pasados=z @ puntos)


def calificar(h: Historia, datos: np.ndarray, n: Numeros = PRINCIPAL) -> tuple[np.ndarray, pd.DataFrame]:
    """Nota de cada señal desde enero de 2022, y qué se aprendió cada mes.

    Cada mes aprende desde cero, con todas las operaciones que ya se habían cerrado
    al empezar. Una abierta no cuenta, porque todavía no se sabe cómo termina. A una
    señal a la que le falta un dato no se le aprende nada, y su nota es 50.

    Args:
        datos: los siete de cada señal de h.senales, también las anteriores a 2022.

    Raises:
        ValueError: si una operación cerrada no tiene resultado, si un mes tiene menos de 200 ejemplos o si una señal queda
            sin nota.

    Returns:
        (una nota de 0 a 100 por cada señal de h.senales, indefinida en las que no se califican; una fila por mes con lo que
        piden informar las reglas en «Aprendizaje de cada mes» y en «Memoria contra aprendizaje»).
    """
    s = h.senales
    enciende, compra, venta, resultado = (s[c].to_numpy() for c in ('enciende', 'compra', 'venta', 'resultado'))
    if not np.isfinite(resultado[venta >= 0]).all():
        raise ValueError("hay una operación cerrada sin resultado")
    y, completa = np.clip(resultado, PERDIDA_AL_APRENDER, n.tope), np.isfinite(datos).all(axis=1)
    nota, meses = np.full(len(s), np.nan), []
    for mes in range(h.meses[h.empieza], h.meses[-1] + 1):
        a, b = np.searchsorted(h.meses, [mes, mes + 1])         # primera hora del mes, y primera del siguiente
        cerrada, este_mes = (venta >= 0) & (venta < a), (enciende >= a) & (enciende < b)
        abierta = (compra >= 0) & (compra < a) & ~cerrada
        ejemplos = cerrada & completa
        if ejemplos.sum() < MINIMO_DE_EJEMPLOS:
            raise ValueError(f"en {h.mercado.horas[a]:%Y-%m} solo hay {ejemplos.sum()} ejemplos para aprender")
        modelo = aprender(datos[ejemplos], y[ejemplos], n.freno)
        nota[este_mes & completa] = modelo.nota(datos[este_mes & completa])
        nota[este_mes & ~completa] = NOTA_SIN_DATOS
        meses.append({
            'mes': h.mercado.horas[a], 'cerradas': int(cerrada.sum()), 'ejemplos': int(ejemplos.sum()),
            'abiertas': int(abierta.sum()),
            'abierta_desde': h.mercado.horas[compra[abierta].min()] if abierta.any() else pd.NaT,
            'dias_abiertas': float((a - compra[abierta]).mean() / 24) if abierta.any() else np.nan,
            **{f'puntos {d}': float(p) for d, p in zip(DATOS, modelo.puntos)},
            'senales': int(este_mes.sum()), 'sin_algun_dato': int((este_mes & ~completa).sum()),
            **dict(zip(('memoria_bajo', 'memoria_medio', 'memoria_alto'), tercios(modelo.pasados, y[ejemplos])))})
    if not np.isfinite(nota[h.del_examen]).all():
        raise ValueError("una señal quedó sin nota")
    return nota, pd.DataFrame(meses)


def peso(nota: np.ndarray) -> np.ndarray:
    """Cuántas veces lo normal se arriesga: nada con 0, lo normal con 50 y el doble con 100."""
    return nota / 50
