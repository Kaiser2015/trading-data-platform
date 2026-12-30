"""
validacion_ronda3.py — Módulo 20: ¿mejora la cuenta si la nota decide cuánto se arriesga?

Aplica «Cómo se decide» de docs/HIPOTESIS_RONDA3.md. Es la primera etapa: si el
modelo ayuda, si la cuenta gana dinero y si supera a la de BTC y ETH. Las ocho
pruebas son la segunda, y se programan solo si hacen falta.

Las cuentas que prueban una idea quedan en el registro. Los giros y los repartos no
se registran uno por uno: son remuestreos de una misma corrida, no ideas nuevas.

Este archivo no se corre. Lo usan ensayo_ronda3.py, con mercados inventados, y
correr_ronda3.py, una sola vez, con los datos reales.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd

from cartera import (CAPITAL_CARTERA, PESO_CERO, SIN_ESPACIO, CostosCartera, ResultadoCartera, RiesgoCartera,
                     conciliar_cartera, correr_experimento_cartera, senales_en_lista, simular)
from descarga import CARPETA_DATOS
from estrategias import tendencia
from modelo_ronda3 import (APRENDE, DATOS, EMPIEZA, FIN, MONEDAS_POR_MES, PERDIDA_AL_APRENDER, PRINCIPAL, SENAL, Historia,
                           Numeros, armar_historia, calificar, peso, siete_datos, tercios, variantes_del_modelo)
from monedas import GRANDES, HORA, al_menos, supera
from registro import contar_intentos
from validacion import caida_maxima
from validacion_ronda2 import (COMPARACION, DATOS_REVISADOS, RONDA1_REVISADA, SOLO_GRANDES, CorridaRechazadaError,
                               cifras_indefinidas, es_positivo, exigir_datos_revisados, exigir_mismos_precios, gana_mas,
                               intervalo_diferencia, listas_descargadas, monedas_descargadas, sharpe_de_rendimientos,
                               sortear_meses, tomar_turno, version_completa, ya_validada)
from validacion_ronda2 import ESTRATEGIA as SIN_MODELO
from validacion_ronda2 import PRINCIPAL as TREINTA_MONEDAS
from validacion_ronda2 import TEXTO as TEXTO_SIN_MODELO

EXAMEN = pd.date_range(EMPIEZA, FIN, freq=HORA)                     # las horas de todas las cuentas: 34.320
DIAS = EXAMEN[::24]
MES = np.asarray((DIAS.year - EMPIEZA.year) * 12 + DIAS.month - 1)  # número de mes de cada día, desde 0
ANUAL = math.sqrt(365)

GIROS_EXIGIDOS = 0.975                      # condición 2: parte de los giros que hay que superar
REPARTOS = 200                              # solo para informar
MEJORES_MESES = 3                           # solo para informar
NUEVAS = 12                                 # variantes que suma esta ronda: la principal, diez y las de BTC y ETH

ESTRATEGIA = 'tendencia_notas'
TEXTO = ('La cuenta de 30 monedas mejora si se arriesga más en las señales que un modelo sencillo califica mejor, '
         'y menos en las otras.')
CAROS = CostosCartera().por(1.5)
# En la cuenta de BTC y ETH con notas lo normal es 0,25 %, para que una nota de 100 no pase del 0,5 % de la ronda 2
RIESGO_GRANDES_CON_NOTAS = RiesgoCartera(por_operacion=0.0025, total=0.01)

# Sin estas cifras no hay veredicto. Las diez variantes se revisan aparte
NECESARIAS = ('sharpe_sin_notas', 'sharpe_con_notas', 'limite_inferior', 'limite_superior', 'giros_superados',
              'mejora_con_costos')
DE_LA_SEGUNDA = ('ganancia', 'ganancia_con_costos', 'sharpe_btc_eth')


# =============================================================================
# UNA CUENTA
# =============================================================================

def rendimientos_de(capital: np.ndarray, horas: pd.DatetimeIndex) -> np.ndarray:
    """Rendimiento de cada día de una cuenta del examen.

    Raises:
        ValueError: si las horas no son exactamente las del período, en orden y sin repetir, o si el capital de alguna no
            es un número.
    """
    if len(capital) != len(EXAMEN) or not horas.equals(EXAMEN):
        raise ValueError("a la cuenta le faltan, le sobran o se le repiten horas")
    if not np.isfinite(capital).all():
        raise ValueError("la cuenta tiene un capital indefinido")
    cierres = np.r_[CAPITAL_CARTERA, capital.reshape(-1, 24)[:, -1]]
    with np.errstate(divide='ignore', invalid='ignore'):        # una cuenta en cero queda sin Sharpe, y ahí se detiene
        return cierres[1:] / cierres[:-1] - 1


def sharpe_anual(rendimientos: np.ndarray) -> float:
    """El Sharpe de la ronda 2, con sus mismas protecciones. Una cuenta quieta vale 0.

    Raises:
        ValueError: si la cuenta se movió sin variar, o si le falta el rendimiento de un día.
    """
    x = sharpe_de_rendimientos(rendimientos) * ANUAL
    if not math.isfinite(x):
        raise ValueError("una cuenta no tiene Sharpe: se movió sin variar, o le falta el rendimiento de un día")
    return x


@dataclass(frozen=True)
class Cuenta:
    """Una cuenta de 20.000 USDT simulados, del 1 de enero de 2022 al 30 de noviembre de 2025."""
    senales: pd.DataFrame = field(repr=False)
    riesgo: RiesgoCartera
    resultado: ResultadoCartera = field(repr=False)

    @property
    def capital(self) -> np.ndarray:
        return self.resultado.curva['capital'].to_numpy()

    @cached_property
    def rendimientos(self) -> np.ndarray:
        return rendimientos_de(self.capital, self.resultado.curva.index)

    @cached_property
    def sharpe(self) -> float:
        return sharpe_anual(self.rendimientos)

    @property
    def ganancia(self) -> float:
        return float(self.capital[-1] - CAPITAL_CARTERA)

    @property
    def parada(self) -> str:
        """Cuándo saltó la parada por caída, o ''."""
        return self.resultado.metricas.loc['CUENTA', 'detenido_el']


def riesgo_de(c: Cuenta) -> dict:
    """Cuánto arriesgó una cuenta y qué señales se perdió. Solo para informar.

    Returns:
        pedido: el promedio de los pesos. 1 es lo normal.
        concedido_pct: suma de lo que planeaba perder cada compra, en porcentaje del capital que había.
        abierto_medio_pct: lo que planeaban perder las posiciones abiertas al cierre de cada hora, frente al capital.
        invertido_medio_pct: dinero en posiciones, frente al capital, también al cierre de cada hora.
        horas_sin_nada_pct: horas que cerraron sin ninguna posición.
        compras, y cuántas quedaron por debajo de lo que pedían: no alcanzaba el tope de riesgo o el efectivo.
        sin_comprar_por_nota_cero y sin_comprar_por_espacio: señales que se perdieron por cada razón.
    """
    s, horas, capital = c.resultado.senales, c.resultado.curva.index, c.capital
    pesos = c.senales['peso'].to_numpy() if 'peso' in c.senales else np.ones(len(s))
    hecha = s['compra'].notna().to_numpy()
    entra = horas.get_indexer(s.loc[hecha, 'compra'])
    sale = np.where(s.loc[hecha, 'venta'].notna(), horas.get_indexer(s.loc[hecha, 'venta']), len(horas))
    planeado, antes = s.loc[hecha, 'riesgo'].to_numpy(), capital[entra - 1]
    pedido = antes * c.riesgo.por_operacion * pesos[hecha]
    abierto, cuantas = np.zeros(len(horas) + 1), np.zeros(len(horas) + 1, dtype=int)
    for tabla, valor in ((abierto, planeado), (cuantas, 1)):
        np.add.at(tabla, entra, valor)
        np.subtract.at(tabla, sale, valor)
    abierto, cuantas = abierto.cumsum()[:-1], cuantas.cumsum()[:-1]
    return {'pedido': float(pesos.mean()), 'concedido_pct': float((planeado / antes).sum() * 100),
            'abierto_medio_pct': float(np.where(cuantas > 0, abierto / capital, 0).mean() * 100),
            'invertido_medio_pct': c.resultado.metricas.loc['CUENTA', 'invertido_medio_pct'],
            'horas_sin_nada_pct': float((cuantas == 0).mean() * 100),
            'compras': int(hecha.sum()), 'compras_reducidas': int(supera(pedido, planeado).sum()),
            'sin_comprar_por_nota_cero': int((s['final'] == PESO_CERO).sum()),
            'sin_comprar_por_espacio': int((s['final'] == SIN_ESPACIO).sum())}


# =============================================================================
# LAS COMPARACIONES
# =============================================================================

def distancias(cuantas: int) -> range:
    """Cuántos lugares se corren las notas en cada giro: todos, menos el 5 % de cada extremo.

    Con enteros, para que el redondeo no quite ni agregue un giro.
    """
    return range(-(-cuantas // 20), 19 * cuantas // 20 + 1)


def giros(nota: np.ndarray) -> Iterator[np.ndarray]:
    """Las mismas notas, en el mismo orden, corridas en círculo: cada señal recibe la que le tocaba a otra."""
    return (np.roll(nota, k) for k in distancias(len(nota)))


def repartos_en_la_hora(nota: np.ndarray, enciende: np.ndarray) -> Iterator[np.ndarray]:
    """Las notas de las señales que se encendieron a la misma hora, repartidas al azar entre ellas.

    Una señal que se encendió sola conserva la suya. Dice si el modelo distingue una
    moneda de otra, o solo un momento de otro. Las señales vienen en orden de llegada.
    """
    azar = np.random.default_rng(0)
    for _ in range(REPARTOS):
        yield nota[np.lexsort((azar.random(len(nota)), enciende))]


def aciertos_superados(nota: np.ndarray, ganado: np.ndarray) -> float | None:
    """En qué parte de los giros la nota y la ganancia van menos juntas que en su lugar.

    Las señales que no se cerraron no cuentan, y cada una conserva su propia
    ganancia. Con menos de tres no se puede medir.
    """
    cerrada = np.isfinite(ganado)
    nota, ganado = nota[cerrada], ganado[cerrada]
    if len(nota) < 3:
        return None
    juntas = (nota - nota.mean()) @ (ganado - ganado.mean())
    return float(np.mean([juntas > (x - x.mean()) @ (ganado - ganado.mean()) for x in giros(nota)]))


def ventaja_de_cada_mes(con: np.ndarray, sin: np.ndarray) -> np.ndarray:
    """Cuánto le sacó una cuenta a la otra en cada mes, sumando los rendimientos de cada día."""
    return np.bincount(MES, con - sin)


def mejora_sin_los_mejores(con: np.ndarray, sin: np.ndarray, cuantos: int = MEJORES_MESES) -> float:
    """Diferencia de Sharpe sin los meses en que la primera cuenta le sacó más ventaja a la otra."""
    mejores = np.argsort(-ventaja_de_cada_mes(con, sin), kind='stable')[:cuantos]
    quedan = ~np.isin(MES, mejores)
    return sharpe_anual(con[quedan]) - sharpe_anual(sin[quedan])


# =============================================================================
# LA DECISIÓN
# =============================================================================

def exigir_numeros(c: dict, cuales: Iterable[str]) -> None:
    """Se detiene si una cifra falta o no es un número finito. Un cálculo que falla no es un veredicto."""
    malas = [k for k in cuales if not isinstance(c.get(k), (int, float)) or not math.isfinite(c[k])]
    if malas:
        raise RuntimeError(f"no hay veredicto: sin un valor definido para {', '.join(malas)}")


def condiciones(c: dict) -> dict[str, bool]:
    """Las cuatro condiciones de una mejora demostrada, además de que el Sharpe con notas sea mayor."""
    return {'intervalo': es_positivo(c['limite_inferior']), 'giros': bool(al_menos(c['giros_superados'], GIROS_EXIGIDOS)),
            'costos': es_positivo(c['mejora_con_costos']), 'variantes': all(map(es_positivo, c['mejoras'].values()))}


def decidir(c: dict) -> str:
    """Primera pregunta: ¿el modelo ayuda? Los tres resultados posibles de las reglas.

    Args:
        c: las cifras de NECESARIAS y, en 'mejoras', la de cada una de las diez variantes.

    Raises:
        RuntimeError: si alguna no es un número finito, o si no son diez variantes.
    """
    exigir_numeros(c, NECESARIAS)
    if set(c['mejoras']) != set(variantes_del_modelo()):
        raise RuntimeError(f"no hay veredicto: las variantes no son las diez de las reglas, sino {sorted(c['mejoras'])}")
    exigir_numeros(c['mejoras'], c['mejoras'])
    if not es_positivo(c['sharpe_con_notas'] - c['sharpe_sin_notas']):
        return 'no mejora'
    return 'mejora demostrada' if all(condiciones(c).values()) else 'mejora sin demostrar'


def segunda_pregunta(c: dict) -> dict[str, bool]:
    """¿Entra al sistema? Lo que hay que cumplir antes de las ocho pruebas, en el orden de las reglas.

    Raises:
        RuntimeError: si alguna de las cifras de las que depende no es un número finito.
    """
    exigir_numeros(c, DE_LA_SEGUNDA)
    return {'la mejora está demostrada': decidir(c) == 'mejora demostrada',
            'gana dinero con los dos costos y sin parada':
                bool(gana_mas(c['ganancia']) and gana_mas(c['ganancia_con_costos'])
                     and not c['parada'] and not c['parada_con_costos']),
            'su Sharpe es mayor que el de BTC y ETH': es_positivo(c['sharpe_con_notas'] - c['sharpe_btc_eth'])}


# =============================================================================
# LA PRIMERA ETAPA
# =============================================================================

def senales_de_btc_y_eth(h: Historia) -> pd.DataFrame:
    """Las de la cuenta de comparación de la ronda 2, desde enero de 2022. Estas dos monedas no dependen de la lista."""
    siempre = np.tile([h.mercado.monedas.index(g) for g in GRANDES], (len(h.puestos), 1))
    s = senales_en_lista(h.mercado, SENAL, siempre)
    return s[s['enciende'] >= h.empieza].reset_index(drop=True)


def notas_de(senales: pd.DataFrame, examen: pd.DataFrame, nota: np.ndarray) -> np.ndarray:
    """La nota que ya tiene cada una de esas señales entre las del examen.

    Raises:
        ValueError: si alguna no tiene: su moneda no estaba en la lista de ese mes.
    """
    clave = ['moneda', 'enciende']
    suya = examen[clave].assign(nota=nota).merge(senales[clave], on=clave, how='right')['nota'].to_numpy()
    if len(suya) != len(senales) or np.isnan(suya).any():
        raise ValueError("hay una señal de BTC o de ETH sin nota: no estaban en la lista de ese mes")
    return suya


def validar(h: Historia, avisar: Callable[[str], None], *, ruta: Path,
            medir: Callable[[Numeros], np.ndarray] | None = None) -> tuple[dict, dict[str, pd.DataFrame]]:
    """Responde la primera pregunta de las reglas, y de la segunda todo lo que va antes de las ocho pruebas.

    Args:
        avisar: recibe el nombre de cada paso que termina. Nunca una cifra.
        ruta: el registro donde se anota. Debe ser una copia (ver correr_ronda3.py): no tiene un valor por defecto, para
            que nadie escriba en registro.db por descuido.
        medir: de dónde salen los siete datos de cada señal. Solo lo cambia el ensayo, que a veces los mide en otro
            mercado.

    Raises:
        CorridaRechazadaError: si el registro ya tiene experimentos de esta ronda, o si otra validación empezó en él.
        ValueError, RuntimeError: en cualquiera de los casos en que las reglas mandan detenerse. No queda ningún veredicto.

    Returns:
        (informe; tablas con la curva y los rendimientos diarios de cada cuenta, las señales con su nota, y los meses).
    """
    if ya_validada(ruta, ESTRATEGIA):
        raise CorridaRechazadaError("El registro ya tiene experimentos de la ronda 3: no se repite")
    tomar_turno(ruta, 'ronda 3')
    m, desde = h.mercado, h.empieza
    horas, medir = m.horas[desde:], medir or (lambda n: siete_datos(h, n))
    examen = h.senales.loc[h.del_examen, ['moneda', 'enciende', 'apaga', 'puesto']].reset_index(drop=True)
    huellas = {'listas': hashlib.sha256(np.ascontiguousarray(h.puestos)).hexdigest()[:12], 'pruebas': version_completa(validar)}

    def poner_notas(n: Numeros) -> tuple[np.ndarray, np.ndarray, pd.DataFrame]:
        """(datos y notas de todas las señales, y lo que se aprendió cada mes) con esos números."""
        datos = medir(n)
        return (datos, *calificar(h, datos, n))

    def correr(senales: pd.DataFrame, riesgo: RiesgoCartera, parametros: dict, n: Numeros | None = None,
               costos: CostosCartera = CostosCartera()) -> Cuenta:
        """Una cuenta que queda en el registro. Sin `n`, es la estrategia de la ronda 2, sin modelo."""
        que = ((SIN_MODELO, TEXTO_SIN_MODELO, parametros, tendencia) if n is None else
               (ESTRATEGIA, TEXTO, parametros | asdict(n), calificar))
        estrategia, texto, parametros, codigo = que
        r, _ = correr_experimento_cartera(m, senales, estrategia, texto, parametros, costos, riesgo, senal=codigo,
                                          huellas=huellas, ruta=ruta, desde=desde)
        return Cuenta(senales, riesgo, r)

    def treinta(nota: np.ndarray | None = None, n: Numeros = PRINCIPAL, costos: CostosCartera = CostosCartera()) -> Cuenta:
        """La cuenta de 30 monedas. Sin nota, todas las señales arriesgan lo normal."""
        v = TREINTA_MONEDAS
        if nota is None:
            return correr(examen, v.riesgo, v.parametros, costos=costos)
        return correr(examen.assign(peso=peso(nota)), v.riesgo, v.parametros, n, costos)

    def superados(otras: Iterable[np.ndarray]) -> float:
        """Qué parte de esas otras notas da un Sharpe menor que las del modelo."""
        def rapido(nota: np.ndarray) -> float:
            capital = simular(m, examen.assign(peso=peso(nota)), riesgo=TREINTA_MONEDAS.riesgo, desde=desde)[0]
            return sharpe_anual(rendimientos_de(capital, horas))
        return float(np.mean([es_positivo(con.sharpe - rapido(x)) for x in otras]))

    # Las notas y las cuatro cuentas que se comparan
    datos, todas, meses = poner_notas(PRINCIPAL)
    nota = todas[h.del_examen]
    avisar('las notas')
    sin, con = treinta(), treinta(nota)
    sin_caros, con_caros = treinta(costos=CAROS), treinta(nota, costos=CAROS)
    avisar('las cuentas')

    # Las cuatro condiciones
    diferencia = intervalo_diferencia(con.rendimientos, sin.rendimientos, DIAS, sortear_meses(MES[-1] + 1))
    avisar('el intervalo')
    giros_superados = superados(giros(nota))
    avisar('los giros')
    variantes = {nombre: treinta(poner_notas(n)[1][h.del_examen], n) for nombre, n in variantes_del_modelo().items()}
    avisar('las diez variantes')

    # BTC y ETH: sin notas, como en la ronda 2, y con las mismas notas
    s_grandes = senales_de_btc_y_eth(h)
    grandes = correr(s_grandes, COMPARACION.riesgo, COMPARACION.parametros)
    grandes_con = correr(s_grandes.assign(peso=peso(notas_de(s_grandes, examen, nota))), RIESGO_GRANDES_CON_NOTAS,
                         COMPARACION.parametros, PRINCIPAL)
    cuentas = {'sin notas': sin, 'con notas': con,
               f'{SOLO_GRANDES}, sin notas': grandes, f'{SOLO_GRANDES}, con notas': grandes_con}
    if not all(conciliar_cartera(m, c.resultado)['coinciden'] for c in [*cuentas.values(), sin_caros, con_caros]):
        raise RuntimeError("los tres cálculos de ganancia no coinciden: no hay veredicto")
    avisar('BTC y ETH')

    # Lo que decide, y lo que solo se informa
    ganado = h.senales['resultado'].clip(PERDIDA_AL_APRENDER, PRINCIPAL.tope).to_numpy()[h.del_examen]
    enero, riesgos = meses.iloc[0], {nombre: riesgo_de(c) for nombre, c in cuentas.items()}
    memoria = [f'memoria_{x}' for x in ('bajo', 'medio', 'alto')]
    c = {'sharpe_sin_notas': sin.sharpe, 'sharpe_con_notas': con.sharpe,
         'limite_inferior': diferencia['limite_inferior'], 'limite_superior': diferencia['intervalo'][1],
         'giros_superados': giros_superados, 'mejora_con_costos': con_caros.sharpe - sin_caros.sharpe,
         'mejoras': {nombre: v.sharpe - sin.sharpe for nombre, v in variantes.items()},
         'ganancia': con.ganancia, 'ganancia_con_costos': con_caros.ganancia,
         'parada': con.parada, 'parada_con_costos': con_caros.parada, 'sharpe_btc_eth': grandes.sharpe,
         'riesgo_pedido': riesgos['con notas']['pedido'],
         'riesgo_concedido': riesgos['con notas']['concedido_pct'] / riesgos['sin notas']['concedido_pct'],
         'mejora_sin_tres_meses': mejora_sin_los_mejores(con.rendimientos, sin.rendimientos),
         'tercios': tercios(nota, ganado), 'aciertos_superados': aciertos_superados(nota, ganado),
         'tercios_de_lo_aprendido': meses[memoria].mean().tolist(),
         'repartos_superados': superados(repartos_en_la_hora(nota, examen['enciende'].to_numpy())),
         'senales': len(nota), 'sin_algun_dato': int(meses['sin_algun_dato'].sum()),
         'cerradas_en_2022': int(enero['cerradas']), 'ejemplos_en_2022': int(enero['ejemplos'])}
    avisar('lo que se informa')

    entra = segunda_pregunta(c)
    informe = {
        'decision': decidir(c), 'condiciones': condiciones(c), 'segunda_pregunta': entra,
        'sigue_a_las_ocho_pruebas': all(entra.values()), 'cifras': c, 'intervalo': diferencia,
        'giros': len(distancias(len(nota))),
        'cuentas': {nombre: {'ganancia': x.ganancia, 'sharpe': x.sharpe, 'parada': x.parada,
                             'caida_maxima_pct': caida_maxima(np.r_[CAPITAL_CARTERA, x.capital]) * 100,
                             'operaciones': x.resultado.metricas.loc['CUENTA', 'num_operaciones'], 'riesgo': riesgos[nombre]}
                    for nombre, x in cuentas.items()},
        'variantes_en_el_registro': contar_intentos(ruta), 'huellas': {'mercado': m.huellas[0], **huellas}}
    if malas := cifras_indefinidas(informe):                    # ninguna, en todo lo que se entrega
        raise RuntimeError(f"hay cifras indefinidas, no hay veredicto: {'; '.join(malas)}")

    todas_las_cuentas = {**cuentas, 'sin notas, costos por 1,5': sin_caros, 'con notas, costos por 1,5': con_caros, **variantes}
    tablas = {'curva': pd.DataFrame({n: x.capital[23::24] for n, x in cuentas.items()}, index=DIAS),
              'diarios': pd.DataFrame({n: x.rendimientos for n, x in todas_las_cuentas.items()}, index=DIAS),
              'senales': tabla_de_senales(h, datos, todas, con, sin),
              'meses': meses.assign(ventaja_pct=ventaja_de_cada_mes(con.rendimientos, sin.rendimientos) * 100)}
    return informe, tablas


def tabla_de_senales(h: Historia, datos: np.ndarray, nota: np.ndarray, con: Cuenta, sin: Cuenta) -> pd.DataFrame:
    """Una fila por señal desde enero de 2020, con todo lo que hace falta para repetir el aprendizaje sin las velas.

    También guarda las notas: la segunda etapa parte de ellas y no las vuelve a calcular.
    """
    s, horas = h.senales, h.mercado.horas

    def fecha(columna: str) -> pd.Series:
        """Vacía si no ocurrió antes del final."""
        hora = s[columna].to_numpy()
        return pd.Series(horas[np.clip(hora, 0, len(horas) - 1)]).where((hora >= 0) & (hora < len(horas)))
    t = pd.DataFrame({'moneda': [h.mercado.monedas[k] for k in s['moneda']], 'puesto': s['puesto'] + 1,
                      **{columna: fecha(columna) for columna in ('enciende', 'apaga', 'compra', 'venta')},
                      **dict(zip(DATOS, datos.T)), 'resultado': s['resultado'], 'nota': nota})
    for nombre, cuenta in (('con_notas', con), ('sin_notas', sin)):
        for columna in ('final', 'riesgo', 'ganancia'):
            suya = pd.Series(cuenta.resultado.senales[columna].to_numpy(), index=t.index[h.del_examen])
            t[f'{columna}_{nombre}'] = suya.reindex(t.index)
    return t


# =============================================================================
# EL INFORME EN PALABRAS
# =============================================================================

def _n(x: float, decimales: int = 2, signo: str = '') -> str:
    """Un número escrito como en los documentos: punto para los miles y coma para los decimales."""
    return f'{x:{signo},.{decimales}f}'.translate(str.maketrans(',.', '.,'))


def redactar(r: dict) -> list[str]:
    """El informe de validar(), en las líneas que se le muestran a Kaiser."""
    c, k, cuentas = r['cifras'], r['condiciones'], r['cuentas']

    def paso(texto: str, bien: bool) -> str:
        return f"  {'CUMPLE   ' if bien else 'NO CUMPLE'}  {texto}"

    def parada(x: str) -> str:
        return f"parada el {x[:10]}" if x else 'sin parada'

    def tres(x: list[float] | None) -> str:
        if x is None:
            return 'no se pudo medir'
        peor, medio, mejor = (_n(y, 2, '+') for y in x)
        return f"peor tercio {peor}, medio {medio}, mejor {mejor}"

    def parte(x: float | None) -> str:
        return 'no se pudo medir' if x is None else f'{_n(100 * x, 1)} de cada 100'
    mejora, si = c['sharpe_con_notas'] - c['sharpe_sin_notas'], list(r['segunda_pregunta'].values())
    bajo, alto = (_n(c[f'limite_{x}'], 3, '+') for x in ('inferior', 'superior'))
    pide, recibe = (_n(100 * c[f'riesgo_{x}'], 0) for x in ('pedido', 'concedido'))
    lineas = [
        "Cantidades en USDT, sobre cuentas simuladas de 20.000, del 1 de enero de 2022 al 30 de noviembre de 2025.", "",
        "PRIMERA PREGUNTA: ¿EL MODELO AYUDA?",
        f"  Sharpe con notas {_n(c['sharpe_con_notas'])}, sin notas {_n(c['sharpe_sin_notas'])}: "
        f"diferencia {_n(mejora, 3, '+')}",
        paso(f"1. Al sortear los meses, la diferencia va de {bajo} a {alto}", k['intervalo']),
        paso(f"2. Las notas en su lugar superan a {parte(c['giros_superados'])} giros ({r['giros']} en total)", k['giros']),
        paso(f"3. Con costos por 1,5, la diferencia es {_n(c['mejora_con_costos'], 3, '+')}", k['costos']),
        paso(f"4. Mejoran {sum(map(es_positivo, c['mejoras'].values()))} de {len(c['mejoras'])} variantes. "
             f"La peor: {min(c['mejoras'], key=c['mejoras'].get)}, {_n(min(c['mejoras'].values()), 3, '+')}", k['variantes']),
        f"  RESULTADO: {r['decision'].upper()}", "",
        "SEGUNDA PREGUNTA: ¿ENTRA AL SISTEMA?",
        paso("1. La mejora está demostrada", si[0]),
        paso(f"2. Gana {_n(c['ganancia'], 0, '+')} con costos normales ({parada(c['parada'])}) y "
             f"{_n(c['ganancia_con_costos'], 0, '+')} con costos por 1,5 ({parada(c['parada_con_costos'])})", si[1]),
        paso(f"3. Su Sharpe es {_n(c['sharpe_con_notas'])}, y el de BTC y ETH sin notas, {_n(c['sharpe_btc_eth'])}", si[2]),
        f"  RESULTADO: {'SIGUE A LAS OCHO PRUEBAS' if r['sigue_a_las_ocho_pruebas'] else 'NO ENTRA'}", "",
        "LO QUE SE INFORMA SIN DECIDIR NADA",
        f"  Aciertos, en veces lo arriesgado: {tres(c['tercios'])}",
        f"    La nota y la ganancia van más juntas que en {parte(c['aciertos_superados'])} giros",
        f"    En las señales con que aprendió: {tres(c['tercios_de_lo_aprendido'])}",
        f"  Sin los tres meses que más ayudaron, la diferencia de Sharpe es {_n(c['mejora_sin_tres_meses'], 3, '+')}",
        f"  Si las notas de una misma hora se reparten al azar, las del modelo superan a {parte(c['repartos_superados'])}",
        f"  Riesgo con notas, frente a lo normal: pide {pide} % y recibe {recibe} %",
        f"  Señales calificadas: {c['senales']}. Con algún dato que falta: {c['sin_algun_dato']}. "
        f"En enero de 2022 aprendió de {c['ejemplos_en_2022']}", ""]
    for nombre, x in cuentas.items():
        g = x['riesgo']
        lineas += [f"  Cuenta {nombre}: gana {_n(x['ganancia'], 0, '+')}, Sharpe {_n(x['sharpe'])}, "
                   f"cae {_n(x['caida_maxima_pct'], 1)} %, {x['operaciones']} operaciones cerradas, {parada(x['parada'])}",
                   f"    Riesgo abierto {_n(g['abierto_medio_pct'])} % en promedio, "
                   f"dinero invertido {_n(g['invertido_medio_pct'], 1)} %, "
                   f"sin nada abierto {_n(g['horas_sin_nada_pct'], 0)} % de las horas",
                   f"    {g['compras']} compras, {g['compras_reducidas']} reducidas por el tope. Se perdieron "
                   f"{g['sin_comprar_por_nota_cero']} señales por nota cero y "
                   f"{g['sin_comprar_por_espacio']} por falta de espacio"]
    return lineas


# =============================================================================
# LOS DATOS REALES
# =============================================================================

def cargar_historia(carpeta: Path = CARPETA_DATOS, revisados: dict[str, str] = DATOS_REVISADOS,
                    ronda1_revisada: str = RONDA1_REVISADA) -> Historia:
    """Arma la historia con la descarga de la ronda 2, desde octubre de 2019.

    Raises:
        FileNotFoundError: si falta la descarga.
        ValueError: si los datos no son los que se revisaron (ver validacion_ronda2.exigir_datos_revisados), si BTC y ETH
            no son iguales a los de la ronda 1, si hay velas del examen o si algún mes no tiene 30 monedas en su lista.
    """
    ronda1 = exigir_datos_revisados(carpeta, revisados, ronda1_revisada)
    h = armar_historia(monedas_descargadas(carpeta), listas_descargadas(carpeta))
    exigir_mismos_precios(h.mercado, ronda1)
    if h.puestos.shape[1] != MONEDAS_POR_MES or (h.puestos[h.meses[h.mercado.hora(APRENDE)]:] < 0).any():
        raise ValueError("hay un mes sin 30 monedas en su lista")
    return h
