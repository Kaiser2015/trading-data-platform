"""
validacion.py — Módulo 12: las ocho pruebas de la etapa 3.

Aplica a cada estrategia las pruebas y los límites aprobados en
docs/HIPOTESIS.md. Una estrategia debe aprobar las ocho. Si falla una, se
descarta: los números no se ajustan para que pase.

Las corridas que prueban una regla quedan en el registro. Las 1.000 mezclas de
stops y las 1.000 versiones al azar no se registran una por una: son
remuestreos de una misma corrida, no ideas nuevas.

Uso:
    python validacion.py                 las dos estrategias (tarda varios minutos)
    python validacion.py tendencia       solo una
"""
from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from analytics import agregar_indicadores
from costos import Costos
from descarga import cargar_velas_diseno
from estrategia import CAPITAL_INICIAL, Resultado, backtest_realista, conciliar_realista
from estrategias import fvg, tendencia
from laboratorio import senal_de_ejemplo
from registro import contar_intentos, correr_experimento
from riesgo import Riesgo

REPETICIONES = 1_000                         # mezclas de stops y versiones al azar
REMUESTREOS = 10_000                         # intervalo de confianza
EXIGIDO = 0.95                               # fracción que debe aprobar en pruebas al azar
CORTE_TRAMOS = pd.Timestamp('2023-01-01')    # datos conocidos / datos nuevos
RETENCION_MINIMA = 0.70                      # el Sharpe puede caer menos de 30 %
CAMBIO_SENSIBILIDAD = 0.20
UMBRAL_MES = 0.05                            # más de +5 % subida, menos de -5 % caída
PERDIDA_MAXIMA_REGIMEN = 0.15
CARPETA_RESULTADOS = Path('resultados')


@dataclass(frozen=True)
class Hipotesis:
    nombre: str
    texto: str
    generar: Callable[..., pd.DataFrame]
    parametros: dict


HIPOTESIS = {
    'tendencia': Hipotesis(
        'tendencia', 'Cuando el precio supera el máximo de 20 días, tiende a seguir subiendo por un tiempo.',
        tendencia, {'velas_entrada': 480, 'velas_salida': 240}),
    'fvg': Hipotesis(
        'fvg', 'Al volver a un hueco alcista (FVG), el precio encuentra compradores y rebota.',
        fvg, {'tamano_minimo': 0.5, 'vigencia': 24, 'permanencia': 24}),
}


# =============================================================================
# MEDIDAS SOBRE LA SUMA DE LAS DOS CUENTAS
# =============================================================================

def cuenta_total(r: Resultado) -> pd.Series:
    """Capital de todas las cuentas sumado, vela por vela."""
    return r.curva.groupby(level=0)['capital'].sum()


def ganancia(r: Resultado) -> float:
    """Ganancia total en USDT, sumando las cuentas."""
    return float(cuenta_total(r).iloc[-1] - CAPITAL_INICIAL * r.curva['ticker'].nunique())


def sharpe_diario(capital: pd.Series, inicial: float) -> tuple[float, np.ndarray]:
    """Sharpe por día (sin anualizar) y los retornos diarios con que se calcula."""
    dias = capital.resample('1D').last()
    retornos = np.diff(np.r_[inicial, dias.to_numpy()]) / np.r_[inicial, dias.to_numpy()[:-1]]
    desviacion = retornos.std(ddof=1)
    return (float(retornos.mean() / desviacion) if desviacion > 0 else 0.0), retornos


def caida_maxima(capital: np.ndarray) -> float:
    """Mayor caída desde un máximo, como fracción positiva."""
    return float((1 - capital / np.maximum.accumulate(capital)).max())


def _sharpe_total(r: Resultado) -> float:
    return sharpe_diario(cuenta_total(r), CAPITAL_INICIAL * r.curva['ticker'].nunique())[0]


# =============================================================================
# HERRAMIENTAS DE LAS PRUEBAS
# =============================================================================

def barajar_senal(simulado: pd.DataFrame, semilla: int) -> pd.DataFrame:
    """Misma cantidad y duración de señales, en otras fechas.

    Corta la señal de cada activo en períodos encendidos y apagados, y baraja
    por separado las duraciones de cada tipo. El comienzo, donde el ATR todavía
    no existe, no se toca.
    """
    azar = np.random.default_rng(semilla)
    partes = []
    for _, g in simulado.groupby('ticker'):
        g = g.sort_index()
        senal = g['senal'].to_numpy().copy()
        inicio = int(np.argmax(np.isfinite(g['ATR14'].to_numpy())))
        resto = senal[inicio:]
        cortes = np.flatnonzero(np.diff(resto)) + 1
        largos = np.diff(np.r_[0, cortes, len(resto)])
        primero = int(resto[0])
        for tipo in (0, 1):                         # períodos alternos: pares e impares
            mismos = slice(tipo, None, 2)
            largos[mismos] = azar.permutation(largos[mismos])
        valores = (np.arange(len(largos)) + primero) % 2
        senal[inicio:] = np.repeat(valores, largos)
        partes.append(g.assign(senal=senal))
    return pd.concat(partes)


def ganancias_por_operacion(r: Resultado) -> np.ndarray:
    """Ganancia neta de cada operación cerrada, en % del capital que tenía su cuenta al entrar."""
    salida = []
    for ticker, ops in r.operaciones.groupby('ticker'):
        capital = r.curva.loc[r.curva['ticker'] == ticker, 'capital']
        previa = capital.index.get_indexer(ops['entrada']) - 1
        salida.append(ops['ganancia'].to_numpy(float) / capital.to_numpy()[previa] * 100)
    return np.concatenate(salida) if salida else np.array([])


def limite_inferior(x: np.ndarray, semilla: int = 0) -> float:
    """Límite inferior del intervalo de 95 % de la media, por remuestreo."""
    if len(x) < 2:
        return -math.inf
    azar = np.random.default_rng(semilla)
    medias = [x[azar.integers(0, len(x), len(x))].mean() for _ in range(REMUESTREOS)]
    return float(np.percentile(medias, 2.5))


def deflated_sharpe(sharpe: float, dias: int, asimetria: float, curtosis: float,
                    varianza_intentos: float, intentos: int) -> float:
    """Probabilidad de que el Sharpe sea mayor que el que daría la suerte tras varios intentos.

    Bailey y López de Prado (2014). Todo en unidades por día, sin anualizar.

    Args:
        dias: número de retornos con que se calculó el Sharpe.
        asimetria, curtosis: forma de esos retornos (3 es la curtosis de la normal).
        varianza_intentos: varianza del Sharpe entre las variantes probadas.
        intentos: cuántas variantes se probaron.
    """
    normal, euler = NormalDist(), 0.5772156649015329
    esperado = 0.0
    if intentos > 1:
        esperado = math.sqrt(varianza_intentos) * ((1 - euler) * normal.inv_cdf(1 - 1 / intentos)
                                                   + euler * normal.inv_cdf(1 - 1 / (intentos * math.e)))
    error = math.sqrt(1 - asimetria * sharpe + (curtosis - 1) / 4 * sharpe ** 2)
    return normal.cdf((sharpe - esperado) * math.sqrt(dias - 1) / error)


def comprar_y_mantener(velas: pd.DataFrame, costos: Costos) -> pd.Series:
    """Capital total de comprar cada activo en la primera vela con mercado y no vender."""
    curvas = []
    for _, g in velas.groupby('ticker'):
        g = g.sort_index()
        con_mercado = g[(g['n_trades'] > 0).cummax()]
        pago = costos.precio_compra(con_mercado['open'].iloc[0]) * (1 + costos.comision)
        curvas.append(CAPITAL_INICIAL * con_mercado['close'] / pago)
    return pd.concat(curvas, axis=1).ffill().sum(axis=1)


def ganancia_por_tipo_de_mes(r: Resultado, velas: pd.DataFrame) -> dict[str, float]:
    """Ganancia en USDT en los meses de subida, caída y lateral de cada activo, sumada."""
    total = {'subida': 0.0, 'caída': 0.0, 'lateral': 0.0}
    for ticker, c in r.curva.groupby('ticker'):
        g = velas[velas['ticker'] == ticker].sort_index()
        precio = g['close'].resample('MS').last()
        cambio = precio / np.r_[g['open'].iloc[0], precio.to_numpy()[:-1]] - 1
        capital = c['capital'].resample('MS').last()
        resultado = np.diff(np.r_[CAPITAL_INICIAL, capital.to_numpy()])
        for x, ganado in zip(cambio.to_numpy(), resultado):
            total['subida' if x > UMBRAL_MES else 'caída' if x < -UMBRAL_MES else 'lateral'] += ganado
    return total


def variantes_de_sensibilidad(parametros: dict) -> list[tuple[str, dict, Riesgo]]:
    """Cada parámetro y la distancia del stop, 20 % arriba y abajo, de a uno."""
    salida = []
    for factor in (1 - CAMBIO_SENSIBILIDAD, 1 + CAMBIO_SENSIBILIDAD):
        for nombre, valor in parametros.items():
            nuevo = round(valor * factor) if isinstance(valor, int) else round(valor * factor, 10)
            salida.append((f'{nombre} = {nuevo}', {**parametros, nombre: nuevo}, Riesgo()))
        multiplo = round(Riesgo().multiplo_atr * factor, 10)
        salida.append((f'stop a {multiplo} ATR', parametros, Riesgo(multiplo_atr=multiplo)))
    return salida


# =============================================================================
# LAS OCHO PRUEBAS
# =============================================================================

def sharpes_de_todas_las_variantes(velas: pd.DataFrame, hipotesis: dict[str, Hipotesis] | None = None,
                                   **registro) -> list[float]:
    """Corre y registra TODAS las variantes de TODAS las estrategias, y devuelve sus Sharpe diarios.

    Se hace antes de validar la primera. Si no, la corrección por intentos sería
    más suave para la estrategia que se valida antes, solo por el orden.
    """
    salida = [_sharpe_total(correr_experimento(
        velas, 'ejemplo_mes1', 'Ninguna ventaja esperada: solo comprueba que el motor funciona con datos reales.',
        {}, senal_de_ejemplo, **registro)[0])]
    for h in (hipotesis or HIPOTESIS).values():
        for _, parametros, riesgo in [('', h.parametros, Riesgo()), *variantes_de_sensibilidad(h.parametros)]:
            salida.append(_sharpe_total(correr_experimento(velas, h.nombre, h.texto, parametros, h.generar,
                                                           riesgo=riesgo, **registro)[0]))
    return salida


def validar(h: Hipotesis, velas: pd.DataFrame, sharpes: list[float], avisar: Callable[[str], None] = print,
            **registro) -> tuple[dict, pd.Series]:
    """Aplica las ocho pruebas a una estrategia.

    Args:
        velas: datos de diseño con indicadores.
        sharpes: resultado de sharpes_de_todas_las_variantes().
        registro: argumentos extra para correr_experimento (los tests cambian `ruta`).

    Raises:
        RuntimeError: si los tres cálculos de ganancia no coinciden, o si el
            registro tiene variantes que no están en `sharpes`.

    Returns:
        (resultado, capital total vela por vela). El resultado es un dict con
        'pruebas' (número, nombre, aprobada y detalle), 'aprobada' y las cifras.
    """
    def correr(datos=velas, parametros=h.parametros, costos=Costos(), riesgo=Riesgo(), desde=None) -> Resultado:
        return correr_experimento(datos, h.nombre, h.texto, parametros, h.generar, costos, riesgo,
                                  desde=desde, **registro)[0]

    pruebas: list[dict] = []

    def anotar(nombre: str, aprobada: bool, detalle: str) -> None:
        pruebas.append({'numero': len(pruebas) + 1, 'nombre': nombre, 'aprobada': bool(aprobada), 'detalle': detalle})
        avisar(f"  {len(pruebas)}. {nombre:<28}{'APRUEBA' if aprobada else 'FALLA':<9}{detalle}")

    base = correr()
    if not conciliar_realista(base)['coinciden'].all():
        raise RuntimeError("Los tres cálculos de ganancia no coinciden: no se puede validar")
    if contar_intentos(**registro) > len(sharpes):
        raise RuntimeError(f"El registro tiene {contar_intentos(**registro)} variantes y aquí solo hay {len(sharpes)}. "
                           "Toda idea que se haya probado debe estar en HIPOTESIS, también las descartadas")
    simulado = h.generar(velas, **h.parametros)
    inicial = CAPITAL_INICIAL * velas['ticker'].nunique()
    curva = cuenta_total(base)

    # 1. Costos
    caros = ganancia(correr(costos=Costos().por(1.5)))
    al_minimo = ganancia(correr(costos=Costos(prob_stop_al_minimo=1)))
    mezclas = np.array([ganancia(backtest_realista(simulado, costos=Costos(prob_stop_al_minimo=0.5, semilla=s)))
                        for s in range(REPETICIONES)])
    ganan = int((mezclas > 0).sum())
    anotar('Costos', caros > 0 and al_minimo > 0 and ganan >= EXIGIDO * REPETICIONES,
           f"costos x1,5: {caros:+,.0f} | stops al mínimo: {al_minimo:+,.0f} | ganan {ganan} de {REPETICIONES} mezclas")

    # 2. Datos nuevos. Los dos tramos empiezan con cuenta nueva, pero el segundo
    # calcula su señal con la historia anterior, que en 2023 ya se conocía.
    antes = _sharpe_total(correr(velas[velas.index < CORTE_TRAMOS])) * math.sqrt(365)
    despues = _sharpe_total(correr(desde=CORTE_TRAMOS)) * math.sqrt(365)
    anotar('Datos nuevos', antes > 0 and despues > 0 and despues >= RETENCION_MINIMA * antes,
           f"Sharpe anual hasta 2022: {antes:.2f} | desde 2023: {despues:.2f}")

    # 3. Contra el azar
    real = ganancia(base)
    azar = np.array([ganancia(backtest_realista(barajar_senal(simulado, s))) for s in range(REPETICIONES)])
    superadas = int((real > azar).sum())
    anotar('Contra el azar', superadas >= EXIGIDO * REPETICIONES,
           f"supera a {superadas} de {REPETICIONES} versiones al azar (mediana del azar: {np.median(azar):+,.0f})")

    # 4. Contra comprar y mantener
    mantener = np.r_[inicial, comprar_y_mantener(velas, Costos()).to_numpy()]
    propia = np.r_[inicial, curva.to_numpy()]
    razon = [((c[-1] / inicial - 1) / caida_maxima(c)) if caida_maxima(c) > 0 else 0.0 for c in (propia, mantener)]
    anotar('Contra comprar y mantener', razon[0] > razon[1],
           f"ganancia entre caída máxima: {razon[0]:.2f} contra {razon[1]:.2f}")

    # 5. Intervalo de confianza
    por_operacion = ganancias_por_operacion(base)
    inferior = limite_inferior(por_operacion)
    media = por_operacion.mean() if len(por_operacion) else 0.0
    anotar('Intervalo de confianza', inferior > 0,
           f"media por operación {media:+.3f} % | límite inferior {inferior:+.3f} % | {len(por_operacion)} operaciones")

    # 6. Corrección por intentos
    sharpe, retornos = sharpe_diario(curva, inicial)
    z = (retornos - retornos.mean()) / (retornos.std() or 1.0)
    dsr = deflated_sharpe(sharpe, len(retornos), float((z ** 3).mean()), float((z ** 4).mean()),
                          float(np.var(sharpes, ddof=1)), len(sharpes))
    anotar('Corrección por intentos', dsr >= EXIGIDO, f"Sharpe corregido {dsr:.3f} con {len(sharpes)} variantes")

    # 7. Sensibilidad
    ganan_todas = {n: ganancia(correr(parametros=p, riesgo=r)) for n, p, r in variantes_de_sensibilidad(h.parametros)}
    peor = min(ganan_todas, key=ganan_todas.get)
    anotar('Sensibilidad', all(g > 0 for g in ganan_todas.values()),
           f"ganan {sum(g > 0 for g in ganan_todas.values())} de {len(ganan_todas)} | la peor: {peor}, {ganan_todas[peor]:+,.0f}")

    # 8. Tipo de mercado
    por_mes = ganancia_por_tipo_de_mes(base, velas)
    paradas = [f'{t} {d[:10]}' for t, d in base.metricas['detenido_el'].items() if d]
    anotar('Tipo de mercado', not paradas and all(g >= -PERDIDA_MAXIMA_REGIMEN * inicial for g in por_mes.values()),
           ' | '.join(f'{k}: {g:+,.0f}' for k, g in por_mes.items())
           + (f" | parada por caída: {', '.join(paradas)}" if paradas else ' | sin parada'))

    fin_de_anio = curva.groupby(curva.index.year).last()
    return {'nombre': h.nombre, 'parametros': h.parametros, 'pruebas': pruebas,
            'aprobada': all(p['aprobada'] for p in pruebas),
            'ganancia': real, 'ganancia_pct': real / inicial * 100, 'caida_maxima_pct': caida_maxima(propia) * 100,
            'mantener_pct': (mantener[-1] / inicial - 1) * 100, 'caida_mantener_pct': caida_maxima(mantener) * 100,
            'sharpe_anual': sharpe * math.sqrt(365), 'sensibilidad': ganan_todas,
            'azar_percentiles': {str(p): float(np.percentile(azar, p)) for p in (5, 50, 95)},
            'mezclas_percentiles': {str(p): float(np.percentile(mezclas, p)) for p in (5, 50, 95)},
            'por_activo': json.loads(base.metricas.to_json(orient='index')),
            'por_anio': dict(zip(map(str, fin_de_anio.index), np.diff(np.r_[inicial, fin_de_anio]).tolist()))}, curva


def main() -> int:
    pedidas = sys.argv[1:] or list(HIPOTESIS)
    if any(p not in HIPOTESIS for p in pedidas):
        print(f"Estrategias disponibles: {', '.join(HIPOTESIS)}")
        return 1
    velas = agregar_indicadores(cargar_velas_diseno())
    CARPETA_RESULTADOS.mkdir(exist_ok=True)
    print("Cantidades en USDT, sobre dos cuentas simuladas de 10.000. Los stops y el azar tardan unos minutos.")
    sharpes = sharpes_de_todas_las_variantes(velas)
    for nombre in pedidas:
        print(f"\n{nombre.upper()}")
        r, curva = validar(HIPOTESIS[nombre], velas, sharpes)
        print(f"  VEREDICTO: {'APRUEBA LAS OCHO' if r['aprobada'] else 'DESCARTADA'} "
              f"({sum(p['aprobada'] for p in r['pruebas'])} de 8)")
        (CARPETA_RESULTADOS / f'{nombre}.json').write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding='utf-8')
        curva.resample('1D').last().to_csv(CARPETA_RESULTADOS / f'{nombre}_curva.csv')
    return 0


if __name__ == '__main__':
    sys.exit(main())
