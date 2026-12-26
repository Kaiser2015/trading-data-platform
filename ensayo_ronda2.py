"""
ensayo_ronda2.py — Módulo 17: las ocho pruebas en mercados inventados.

Antes de usar datos reales, todo el proceso de la ronda 2 se corre en 200
mercados donde ninguna regla puede ganar: el precio de cada hora sube o baja
sin que nada anterior ayude a saberlo, y encima hay costos. Si más de 10
aprueban las ocho pruebas, las pruebas están mal y se corrigen.

Lo que sí imitan los mercados inventados es lo que podría engañar a las
pruebas: monedas que se mueven juntas, épocas tranquilas y épocas violentas,
saltos, monedas que nacen y mueren, y volúmenes que cambian de puesto.

Uso (no usa datos reales ni escribe en registro.db):
    python ensayo_ronda2.py          los 200 mercados: cerca de una hora con numba, y muchas más sin él
    python ensayo_ronda2.py 3        solo los 3 primeros

Si se interrumpe, vuelve a correrlo: sigue donde iba, mientras no cambie el código.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from analytics import agregar_indicadores
from cartera import armar_mercado, tabla_de_puestos
from descarga import completar_grilla, lista_meses
from descarga_ronda2 import PRIMER_MES, PRIMERA_LISTA, PUESTOS_GUARDADOS, ULTIMO_MES
from estrategias import tendencia
from monedas import GRANDES, HORA, listas_mensuales, resumir_por_dia, separar_monedas
from registro import _huella_archivos
from validacion import CARPETA_RESULTADOS
from validacion_ronda2 import FIN, INICIO, PRINCIPAL, Datos, validar, variantes_de_la_prueba_7

MERCADOS = 200
MAXIMO_APROBADOS = 10
CODIGO = ['cartera.py', 'ensayo_ronda2.py', 'estrategias.py', 'monedas.py', 'riesgo.py', 'validacion_ronda2.py']
DESDE_EL_INICIO, NACEN = 48, 26             # monedas que ya existían en octubre de 2019 y monedas nuevas
MUEREN, SALTAN, PAUSAN = 12, 2, 2
VOLATILIDAD_HORA = 0.0064                   # del mercado en general: cerca de 60 % anual


def _ondas(g: np.random.Generator, dias: int, cuantas: int, memoria: float, tamano: float) -> np.ndarray:
    """Valores diarios que suben y bajan alrededor de 0 y tardan unos `memoria` días en olvidar."""
    x, queda = np.empty((cuantas, dias)), np.exp(-1 / memoria)
    x[:, 0] = g.normal(0, tamano, cuantas)
    for d in range(1, dias):
        x[:, d] = queda * x[:, d - 1] + g.normal(0, tamano * np.sqrt(1 - queda ** 2), cuantas)
    return x


def _epocas(g: np.random.Generator, dias: int, cuantas: int) -> np.ndarray:
    """Volatilidad de cada día, con épocas tranquilas y violentas. Vale 1 en promedio."""
    return np.exp(_ondas(g, dias, cuantas, 33, 0.45) - 0.45 ** 2 / 2)


def _sacudidas(g: np.random.Generator, forma: tuple[int, int]) -> np.ndarray:
    """Multiplicador de cada hora que produce colas gruesas (como una t de Student con 5 grados)."""
    return np.sqrt(3 / g.chisquare(5, forma))


def mercado_inventado(semilla: int) -> dict[str, pd.DataFrame]:
    """Velas de 1 hora de unas 74 monedas cuyo precio no se puede predecir.

    En cada hora, el precio esperado al cierre es el de la apertura. El mínimo y
    el máximo salen de la distribución exacta de un camino con esa apertura, ese
    cierre y esa volatilidad, para que vender en un stop tampoco dé ventaja.

    Returns:
        Nombre -> velas publicadas, como las que entrega descarga_ronda2.leer_velas.
    """
    g = np.random.default_rng([semilla, 2026])
    horas = pd.date_range(pd.Timestamp(PRIMER_MES), FIN, freq=HORA, name='timestamp')
    n, m = len(horas), DESDE_EL_INICIO + NACEN
    dia = np.arange(n) // 24
    nombres = [*GRANDES, *(f'M{k:02d}' for k in range(2, m))]

    # Volatilidad: una parte común a todas y una propia de cada moneda
    beta = np.r_[1.0, 1.25, g.uniform(1.2, 1.9, m - 2)][:, None]
    propia = np.r_[0.0022, 0.0040, g.uniform(0.004, 0.008, m - 2)][:, None]
    comun = VOLATILIDAD_HORA * _epocas(g, dia[-1] + 1, 1)[:, dia] * _sacudidas(g, (1, n))
    sola = propia * _epocas(g, dia[-1] + 1, m)[:, dia] * _sacudidas(g, (m, n))
    volatilidad = np.sqrt((beta * comun) ** 2 + sola ** 2)
    cambio = beta * comun * g.normal(size=(1, n)) + sola * g.normal(size=(m, n)) - volatilidad ** 2 / 2

    log_cierre = np.log(np.r_[9000, 200, g.lognormal(1, 2, m - 2)])[:, None] + np.cumsum(cambio, axis=1)
    log_abre = log_cierre - cambio
    puente = [np.sqrt(cambio ** 2 - 2 * volatilidad ** 2 * np.log(g.random((m, n)))) for _ in range(2)]
    abre, cierra = np.exp(log_abre), np.exp(log_cierre)
    minimo, maximo = np.exp(log_abre + (cambio - puente[0]) / 2), np.exp(log_abre + (cambio + puente[1]) / 2)

    # Volumen: cambia de puesto con el tiempo, y sube con el movimiento y con la subida del último mes
    tamano = np.log(np.r_[2e9, 1e9, g.lognormal(17.5, 0.8, m - 2)])[:, None]
    rumbo = _ondas(g, dia[-1] + 1, m, 60, 1.0)[:, dia]
    del_mes = np.zeros((m, n))
    del_mes[:, 720:] = log_cierre[:, 720:] - log_cierre[:, :-720]
    volumen = np.exp(tamano + rumbo * np.r_[0.3, 0.3, np.ones(m - 2)][:, None] + del_mes
                     + g.normal(0, 0.5, (m, n))) / 24 * (0.5 + np.abs(cambio) / volatilidad)
    operaciones = np.where(g.random((m, n)) < 0.0005, 0, 1 + (volumen / 400).astype(np.int64))

    # Horas en que todo Binance estuvo parado
    hay = np.ones(n, dtype=bool)
    for inicio in g.integers(24, n - 24, 15):
        hay[inicio:inicio + g.integers(1, 7)] = False

    nace = np.r_[np.zeros(DESDE_EL_INICIO, dtype=int), np.sort(g.integers(90 * 24, n - 150 * 24, NACEN))]
    especiales = g.permutation(np.arange(2, m))
    fin = np.full(m, n)
    for k in especiales[:MUEREN]:
        fin[k] = g.integers(nace[k] + 100 * 24, n)
    velas = {}
    for k, nombre in enumerate(nombres):
        existe = hay & (np.arange(n) >= nace[k]) & (np.arange(n) < fin[k])
        factor = np.ones(n)
        if k in especiales[MUEREN:MUEREN + SALTAN + PAUSAN]:
            corte = g.integers(nace[k] + 100 * 24, n - 24 * 24)
            salta = k in especiales[MUEREN:MUEREN + SALTAN]
            existe[corte:corte + (g.integers(1, 60) if salta else g.integers(72, 400))] = False
            factor[corte:] = 1000.0 if salta else 1.0               # mil fichas viejas por una nueva
        velas[nombre] = pd.DataFrame({
            'open': abre[k] * factor, 'high': maximo[k] * factor, 'low': minimo[k] * factor, 'close': cierra[k] * factor,
            'volumen_usdt': volumen[k], 'compra_usdt': volumen[k] / 2, 'n_trades': operaciones[k]}, index=horas)[existe]
    return velas


def _para_ronda1(velas: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """BTC y ETH en el formato de la ronda 1, con sus indicadores."""
    partes = [v[v.index >= INICIO].assign(ticker=t, volume=v['volumen_usdt'] / v['close'], delta=0.0)
              for t, v in ((g, velas[g]) for g in GRANDES)]
    return agregar_indicadores(completar_grilla(pd.concat(partes).drop(columns=['volumen_usdt', 'compra_usdt'])))


def armar_datos(velas: dict[str, pd.DataFrame]) -> Datos:
    """Hace con velas inventadas lo mismo que descarga_ronda2 y validacion_ronda2 con las reales."""
    monedas = [x for nombre, v in velas.items() for x in separar_monedas(nombre, v, FIN)]
    meses = [pd.Timestamp(x) for x in lista_meses(PRIMERA_LISTA, ULTIMO_MES)]
    listas = listas_mensuales(resumir_por_dia(monedas), meses, PUESTOS_GUARDADOS)
    usadas = set(listas['moneda']) | set(GRANDES)
    variantes = {(v.entrada, v.salida) for v in [PRINCIPAL, *variantes_de_la_prueba_7()]}
    mercado = armar_mercado((x for x in monedas if x.nombre in usadas), INICIO, FIN, sorted(variantes), tendencia)
    return Datos(mercado, tabla_de_puestos(mercado, listas), _para_ronda1(velas))


def ensayar(semilla: int) -> dict:
    """Las ocho pruebas completas en un mercado inventado, con un registro propio que se borra al final."""
    inicio = time.perf_counter()
    datos = armar_datos(mercado_inventado(semilla))
    with tempfile.TemporaryDirectory() as t:
        r, _ = validar(datos, avisar=lambda _: None, ruta=Path(t) / 'registro.db')
    cifras = {c: round(r[c], 4) for c in ['ganancia', 'sharpe_anual', 'azar_superado', 'mensual_limite_inferior',
                                          'sharpe_corregido', 'sharpe_de_la_suerte']}
    return {'semilla': semilla, 'aprobadas': [p['numero'] for p in r['pruebas'] if p['aprobada']],
            'decision': r['decision'], **cifras, 'sharpe_btc_eth': round(r['comparacion']['sharpe_anual'], 4),
            'operaciones': r['metricas']['num_operaciones'], 'monedas_perdidas': r['metricas']['monedas_perdidas'],
            'segundos': round(time.perf_counter() - inicio, 1)}


def resumir(filas: list[dict]) -> dict:
    """Cuántos mercados aprueban cada prueba, las ocho, y cada resultado."""
    return {'mercados': len(filas), 'aprueban_las_ocho': sum(len(f['aprobadas']) == 8 for f in filas),
            'por_prueba': {str(k): sum(k in f['aprobadas'] for f in filas) for k in range(1, 9)},
            'decisiones': {d: sum(f['decision'] == d for f in filas)
                           for d in ('mejora demostrada', 'mejora sin demostrar', 'no mejora')},
            'ganancia_mediana': float(np.median([f['ganancia'] for f in filas]))}


def main() -> int:
    cuantos = int(sys.argv[1]) if len(sys.argv) > 1 else MERCADOS
    CARPETA_RESULTADOS.mkdir(exist_ok=True)
    ruta = CARPETA_RESULTADOS / 'ensayo_ronda2.json'
    version = _huella_archivos([Path(__file__).with_name(n) for n in CODIGO])
    previo = json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    filas = previo['mercados'][:cuantos] if previo.get('version') == version else []
    with ProcessPoolExecutor() as grupo:
        for f in grupo.map(ensayar, range(len(filas), cuantos)):
            filas.append(f)
            print(f"  mercado {f['semilla']:>3}: aprueba {len(f['aprobadas'])} de 8 {f['aprobadas']}, {f['decision']}", flush=True)
            ruta.write_text(json.dumps({'version': version, 'resumen': resumir(filas), 'mercados': filas},
                                       ensure_ascii=False, indent=1), encoding='utf-8')
    r = resumir(filas)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    bien = r['aprueban_las_ocho'] <= MAXIMO_APROBADOS * cuantos / MERCADOS
    print("Las pruebas pasan el ensayo." if bien else "Aprueban demasiados: hay que corregir las pruebas antes de seguir.")
    return 0 if bien else 1


if __name__ == '__main__':
    sys.exit(main())
