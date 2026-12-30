"""
ensayo_ronda2.py — Módulo 17: las ocho pruebas en mercados inventados.

Antes de usar datos reales, todo el proceso de la ronda 2 se corre en 200
mercados donde ninguna regla tiene ventaja: el precio de cada hora sube o baja
sin que nada anterior ayude a saber hacia dónde. Una regla puede ganar ahí por
suerte, pero no en promedio, y encima paga costos. Si más de 10 aprueban las
ocho pruebas, las pruebas están mal y se corrigen.

Lo que sí imitan los mercados inventados es lo que podría engañar a las
pruebas: monedas que se mueven juntas, épocas tranquilas y épocas violentas,
saltos, monedas que nacen y mueren, y volúmenes que cambian de puesto.

La prueba 3 tiene un ensayo propio: 800 mercados más sin ventaja, para saber
cuántas veces aprueba por suerte, y 200 con una ventaja conocida, para saber
cuántas veces la detecta. Por suerte debe aprobar como máximo 5 de cada 100. Con
esa frecuencia exacta, en 800 mercados saldrían más de 52 solo 2 o 3 veces de
cada 100, así que ese es el límite.

Uso (no usa datos reales ni escribe en registro.db; con numba tarda horas):
    python ensayo_ronda2.py               las ocho pruebas en 200 mercados
    python ensayo_ronda2.py --prueba3     la prueba 3 en otros 1.000
    python ensayo_ronda2.py 3             las ocho pruebas en 3 mercados, para mirar cómo funciona

Si se interrumpe, vuelve a correrlo: sigue donde iba, mientras no cambie el código.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from analytics import agregar_indicadores
from cartera import CAPITAL_CARTERA, armar_mercado, simular, tabla_de_puestos
from descarga import lista_meses
from descarga_ronda2 import PRIMER_MES, PRIMERA_LISTA, PUESTOS_GUARDADOS, ULTIMO_MES
from estrategias import tendencia
from monedas import GRANDES, HORA, PRECIOS, Moneda, listas_mensuales, resumir_por_dia, separar_monedas, supera
from validacion import CARPETA_RESULTADOS
from validacion_ronda2 import (EXIGIDO_AZAR, FIN, INICIO, PRINCIPAL, REPETICIONES, Datos, agitacion, calendarios_al_azar,
                               gana_mas, ganancia_final, sharpe_de_rendimientos, validar, variantes_de_la_prueba_7,
                               version_completa)

# Las semillas 0 a 199 fueron el primer ensayo, y de la 2500 a la 2739 se usaron para escoger el límite de la
# prueba 3. Ninguna sirve para comprobarlo: las de aquí son nuevas
OCHO_PRUEBAS = range(1000, 1200)
SOLO_PRUEBA_3 = range(1200, 2000)
CON_VENTAJA, VENTAJA = range(3000, 3200), 0.035
MAXIMO_APROBADOS = 10                       # las ocho pruebas, de los 200 de OCHO_PRUEBAS
MAXIMO_PRUEBA_3 = 52                        # de los 800 de SOLO_PRUEBA_3: 5 de cada 100, más el margen del azar
AGITACION_ALTA = 3                          # solo para informar: ahí la prueba 3 deja pasar más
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


def mercado_inventado(semilla: int, ventaja: float = 0.0) -> dict[str, pd.DataFrame]:
    """Velas de 1 hora de unas 74 monedas cuyo precio no se puede predecir, salvo que se pida una ventaja.

    En cada hora, el precio esperado al cierre es el de la apertura. El mínimo
    sale de la distribución exacta de un camino con esa apertura, ese cierre y
    esa volatilidad, para que vender en un stop tampoco dé ventaja. El máximo
    también, pero cada uno por su lado: no sirven para probar una regla que
    dependa de cuál se tocó primero. Una vela sin operaciones es plana, al último
    precio y sin volumen, como las de Binance.

    Args:
        ventaja: fuerza de las tendencias. Con 0 no hay. Con más, los precios
            tienden a seguir unos 20 días en la misma dirección, y una regla de
            tendencia gana en promedio. Sirve para saber si las pruebas detectan
            una ventaja que sí existe.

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
    if ventaja:
        otro = np.random.default_rng([semilla, 77])                 # aparte, para no cambiar el resto del mercado
        rumbos = 0.77 * _ondas(otro, dia[-1] + 1, 1, 20, 1.0) + 0.64 * _ondas(otro, dia[-1] + 1, m, 20, 1.0)
        cambio += ventaja * volatilidad * rumbos[:, dia]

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
        v = pd.DataFrame({
            'open': abre[k] * factor, 'high': maximo[k] * factor, 'low': minimo[k] * factor, 'close': cierra[k] * factor,
            'volumen_usdt': volumen[k], 'compra_usdt': volumen[k] / 2, 'n_trades': operaciones[k]}, index=horas)[existe]
        quieta = v['n_trades'] == 0
        ultimo = v['close'].mask(quieta).ffill()
        v[PRECIOS] = v[PRECIOS].mask(quieta, ultimo, axis=0)
        v[['volumen_usdt', 'compra_usdt']] = v[['volumen_usdt', 'compra_usdt']].mask(quieta, 0.0)
        velas[nombre] = v[ultimo.notna()]                       # la historia empieza con la primera operación
    return velas


def _para_ronda1(monedas: list[Moneda]) -> pd.DataFrame:
    """BTC y ETH en el formato de la ronda 1, con sus indicadores. Son las mismas velas que usa la ronda 2."""
    partes = [m.velas[m.velas.index >= INICIO].assign(ticker=m.nombre, volume=m.velas['volumen_usdt'] / m.velas['close'],
                                                      delta=0.0) for m in monedas if m.nombre in GRANDES]
    return agregar_indicadores(pd.concat(partes).drop(columns=['volumen_usdt', 'compra_usdt']))


def armar_datos(velas: dict[str, pd.DataFrame], completos: bool = True) -> Datos:
    """Hace con velas inventadas lo mismo que descarga_ronda2 y validacion_ronda2 con las reales.

    Args:
        completos: False prepara solo lo que usa la prueba 3, que es más rápido.
    """
    monedas = [x for nombre, v in velas.items() for x in separar_monedas(nombre, v, FIN)]
    meses = [pd.Timestamp(x) for x in lista_meses(PRIMERA_LISTA, ULTIMO_MES)]
    listas = listas_mensuales(resumir_por_dia(monedas), meses, PUESTOS_GUARDADOS)
    usadas = set(listas['moneda']) | set(GRANDES)
    variantes = {(v.entrada, v.salida) for v in [PRINCIPAL, *(variantes_de_la_prueba_7() if completos else [])]}
    mercado = armar_mercado((x for x in monedas if x.nombre in usadas), INICIO, FIN, sorted(variantes), tendencia)
    return Datos(mercado, tabla_de_puestos(mercado, listas), _para_ronda1(monedas) if completos else pd.DataFrame())


def ensayar(semilla: int) -> dict:
    """Las ocho pruebas completas en un mercado inventado, con un registro propio que se borra al final."""
    inicio = time.perf_counter()
    datos = armar_datos(mercado_inventado(semilla))
    with tempfile.TemporaryDirectory() as t:
        r = validar(datos, lambda _: None, ruta=Path(t) / 'registro.db')[0]
    cifras = {c: round(r[c], 4) for c in ['ganancia', 'sharpe_anual', 'azar_superado', 'agitacion', 'mensual_limite_inferior',
                                          'sharpe_corregido', 'sharpe_de_la_suerte']}
    return {'semilla': semilla, 'aprobadas': [p['numero'] for p in r['pruebas'] if p['aprobada']],
            'decision': r['decision'], **cifras, 'sharpe_btc_eth': round(r['comparacion']['sharpe_anual'], 4),
            'ganancia_rivales': [round(x['ganancia'], 4) for x in r['rivales'].values()],
            'diferencia_limite_inferior': round(r['comparacion']['diferencia_sharpe_95']['limite_inferior'], 4),
            'sorteos_quietos': r['comparacion']['diferencia_sharpe_95']['sorteos_quietos'],
            'operaciones': r['metricas']['num_operaciones'], 'monedas_perdidas': r['metricas']['monedas_perdidas'],
            'segundos': round(time.perf_counter() - inicio, 1)}


def sharpe_rapido(capital: np.ndarray) -> float:
    """Sharpe diario de una cuenta que empieza a las 00:00. Es el de validacion_ronda2.sharpe_de, sin pasar por pandas.

    Un último día incompleto también cuenta, con su último capital (sexta auditoría, B28).
    """
    cierres = np.r_[CAPITAL_CARTERA, capital[23::24], capital[len(capital) - len(capital) % 24:][-1:]]
    return sharpe_de_rendimientos(np.diff(cierres) / cierres[:-1])


def medir_prueba_3(semilla: int, ventaja: float = 0.0) -> dict:
    """La prueba 3 sola, en un mercado inventado: cuántos calendarios supera la estrategia.

    También cuenta cuántos superaría si se comparara el Sharpe, que fue la otra
    forma de corregir la prueba que se consideró.

    Raises:
        ValueError: si alguna cifra no es un número. Un Sharpe que no existe no
            es una derrota (sexta auditoría, B27).
    """
    datos = armar_datos(mercado_inventado(semilla, ventaja), completos=False)
    capital = simular(datos.mercado, datos.senales(PRINCIPAL), riesgo=PRINCIPAL.riesgo)[0]
    azar, _ = calendarios_al_azar(datos, lambda x: (ganancia_final(x), sharpe_rapido(x)))
    ganancia, sharpe = ganancia_final(capital), sharpe_rapido(capital)
    if not (np.isfinite(azar).all() and np.isfinite([ganancia, sharpe]).all()):
        raise ValueError(f"hay cuentas sin un resultado definido en el mercado {semilla}")
    return {'semilla': semilla, 'ganancia': round(ganancia, 2), 'sharpe_anual': round(sharpe * 365 ** 0.5, 4),
            'azar_superado': int(gana_mas(ganancia, azar[:, 0]).sum()),
            'azar_superado_en_sharpe': int(supera(sharpe, azar[:, 1]).sum()),
            'agitacion': round(agitacion(datos), 2)}


def resumir(filas: list[dict]) -> dict:
    """Cuántos mercados aprueban cada prueba, las ocho, y cada resultado."""
    return {'mercados': len(filas), 'aprueban_las_ocho': sum(len(f['aprobadas']) == 8 for f in filas),
            'por_prueba': {str(k): sum(k in f['aprobadas'] for f in filas) for k in range(1, 9)},
            'decisiones': {d: sum(f['decision'] == d for f in filas)
                           for d in ('mejora demostrada', 'mejora sin demostrar', 'no mejora')},
            'ganancia_mediana': float(np.median([f['ganancia'] for f in filas]))}


def resumir_prueba_3(filas: list[dict]) -> dict:
    """Cuántos mercados aprueban la prueba 3 con el límite nuevo, con el anterior y comparando el Sharpe."""
    ganancia, sharpe, agitados = (np.array([f[c] for f in filas])
                                  for c in ('azar_superado', 'azar_superado_en_sharpe', 'agitacion'))
    aprueban, agitados = ganancia >= EXIGIDO_AZAR * REPETICIONES, agitados >= AGITACION_ALTA
    return {'mercados': len(filas), 'aprueban': int(aprueban.sum()),
            'muy_agitados': int(agitados.sum()), 'muy_agitados_que_aprueban': int((aprueban & agitados).sum()),
            'aprobaban_con_950': int((ganancia >= 0.95 * REPETICIONES).sum()),
            'aprobarian_por_sharpe_con_950': int((sharpe >= 0.95 * REPETICIONES).sum()),
            'sharpe_medio': round(float(np.mean([f['sharpe_anual'] for f in filas])), 3),
            'agitacion_media': round(float(np.mean([f['agitacion'] for f in filas])), 2)}


def _correr(funcion: Callable[[int], dict], semillas: range, resumen: Callable[[list[dict]], dict], ruta: Path) -> dict:
    """Corre los mercados que falten, guarda cada uno al terminar y devuelve el resumen.

    El archivo queda con los mercados que se pidieron, y ninguno más.
    """
    version, parcial = version_completa(ensayar), ruta.with_suffix('.parcial')
    previo = json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    filas = previo['mercados'][:len(semillas)] if previo.get('version') == version else []
    if [f['semilla'] for f in filas] != list(semillas[:len(filas)]):
        filas = []                                          # no son los mercados que tocan: se corren todos

    def guardar() -> None:
        parcial.write_text(json.dumps({'version': version, 'resumen': resumen(filas), 'mercados': filas},
                                      ensure_ascii=False, indent=1), encoding='utf-8')
        parcial.replace(ruta)                               # si se corta justo al escribir, lo anterior sigue entero
    with ProcessPoolExecutor() as grupo:
        for f in grupo.map(funcion, semillas[len(filas):]):
            filas.append(f)
            print(f"  mercado {f['semilla']}: supera a {f['azar_superado']} calendarios"
                  + (f", aprueba {f['aprobadas']}, {f['decision']}" if 'aprobadas' in f else ''), flush=True)
            guardar()
    guardar()                                               # por si el archivo tenía mercados de más
    print(json.dumps(resumen(filas), ensure_ascii=False, indent=2))
    return resumen(filas)


def main() -> int:
    CARPETA_RESULTADOS.mkdir(exist_ok=True)
    if sys.argv[1:] == ['--prueba3']:
        print(f"Prueba 3 en {len(SOLO_PRUEBA_3)} mercados sin ventaja")
        r = _correr(medir_prueba_3, SOLO_PRUEBA_3, resumir_prueba_3, CARPETA_RESULTADOS / 'ensayo_prueba3_sin_ventaja.json')
        print(f"Prueba 3 en {len(CON_VENTAJA)} mercados con ventaja")
        _correr(partial(medir_prueba_3, ventaja=VENTAJA), CON_VENTAJA, resumir_prueba_3,
                CARPETA_RESULTADOS / 'ensayo_prueba3_con_ventaja.json')
        bien = r['aprueban'] <= MAXIMO_PRUEBA_3
    elif len(sys.argv) > 1:
        _correr(ensayar, OCHO_PRUEBAS[:int(sys.argv[1])], resumir, Path(tempfile.gettempdir()) / 'ensayo_de_prueba.json')
        return 0
    else:
        r = _correr(ensayar, OCHO_PRUEBAS, resumir, CARPETA_RESULTADOS / 'ensayo_ronda2.json')
        bien = r['aprueban_las_ocho'] <= MAXIMO_APROBADOS
    print("Las pruebas pasan el ensayo." if bien else "Aprueban demasiados: hay que corregir las pruebas antes de seguir.")
    return 0 if bien else 1


if __name__ == '__main__':
    sys.exit(main())
