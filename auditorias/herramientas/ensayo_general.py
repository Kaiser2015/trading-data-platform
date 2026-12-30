"""
ensayo_general.py — La primera etapa de la ronda 3, completa, con la descarga de verdad y precios inventados.

De datos/ solo usa lo que no dice nada del resultado: qué monedas hay, cuándo empieza y
cuándo deja de operar cada una, en qué horas no hubo operaciones y qué monedas están en
la lista de cada mes. Los precios y los volúmenes se inventan. Así se prueba el programa
con la forma exacta de los datos reales, sin calcular nada sobre ellos.

Todo ocurre en una carpeta temporal, con una copia del registro. Los dos controles se dan
por hechos: este ensayo no los reemplaza. Al final rehace el resultado por otro camino
(rehacer_mercado.py). No escribe nada en el proyecto.

La semilla también decide la fuerza de las tendencias inventadas. Con las que son
múltiplos de 3 no hay ninguna.

Uso, desde la carpeta del proyecto (necesita datos/; con numba, unos cinco minutos por semilla):
    python auditorias/herramientas/ensayo_general.py 1 2 3
    python auditorias/herramientas/ensayo_general.py --datos otra/carpeta/datos 1
"""
from __future__ import annotations

import contextlib
import functools
import io
import json
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd

PROYECTO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PROYECTO), str(Path(__file__).resolve().parent)]

import correr_ronda3  # noqa: E402
import rehacer_mercado  # noqa: E402
from analytics import agregar_indicadores  # noqa: E402
from descarga import CARPETA_DATOS, INICIO_EXAMEN, cargar_velas_diseno  # noqa: E402
from descarga_ronda2 import huellas_de_archivos, version_datos  # noqa: E402
from monedas import Moneda, guardar_monedas, leer_monedas  # noqa: E402
from registro import contar_intentos, huella_datos  # noqa: E402
from validacion_ronda3 import cargar_historia  # noqa: E402

DIAS_DE_MEMORIA = 20                        # cuánto duran las rachas de los precios inventados
FUERZAS = (0.0, 0.02, 0.05)                 # según la semilla


def _lento(g: np.random.Generator, dias: int) -> np.ndarray:
    """Un número que cambia despacio, uno por día."""
    paso, x = np.exp(-1 / DIAS_DE_MEMORIA), np.empty(dias)
    x[0] = g.normal()
    for k, z in enumerate(g.normal(0, np.sqrt(1 - paso ** 2), dias - 1), start=1):
        x[k] = paso * x[k - 1] + z
    return x


def inventar(datos: Path, semilla: int) -> Iterator[Moneda]:
    """Las mismas monedas, con las mismas horas y las mismas pausas. Los precios y los volúmenes son inventados."""
    g = np.random.default_rng([semilla, 3030])
    horas = pd.date_range('2017-01-01', INICIO_EXAMEN, freq='h')
    tendencia = FUERZAS[semilla % 3]
    comun = 0.006 * (g.normal(size=len(horas)) + tendencia * _lento(g, len(horas) // 24 + 1)[np.arange(len(horas)) // 24])
    for x in leer_monedas(datos / 'ronda2'):
        n, para = len(x.velas), (x.velas['n_trades'] == 0).to_numpy()
        dia, a = np.arange(n) // 24, horas.get_loc(x.velas.index[0])
        fuerza = g.uniform(0.003, 0.009)
        cambio = comun[a:a + n] + fuerza * (g.normal(size=n) + tendencia * _lento(g, dia[-1] + 1)[dia])
        cambio[para] = 0
        cierra = g.lognormal(1, 2) * np.exp(np.cumsum(cambio))
        abre = np.r_[cierra[0], cierra[:-1]]
        alto = np.maximum(abre, cierra) * (1 + g.exponential(0.003, n))
        bajo = np.minimum(abre, cierra) * (1 - g.exponential(0.003, n))
        volumen = np.exp(g.normal(12, 1) + _lento(g, dia[-1] + 1)[dia] + g.normal(0, 0.5, n))
        v = pd.DataFrame({'open': abre, 'high': np.where(para, cierra, alto), 'low': np.where(para, cierra, bajo), 'close': cierra,
                          'volumen_usdt': np.where(para, 0, volumen), 'compra_usdt': np.where(para, 0, volumen / 2),
                          'n_trades': np.where(para, 0, 9)}, index=x.velas.index)
        yield Moneda(x.nombre, v, x.muere, x.motivo)


def armar_descarga(datos: Path, destino: Path, semilla: int) -> tuple[dict[str, str], str]:
    """Deja en `destino` una descarga como la de verdad. Devuelve las huellas que hay que esperar."""
    ronda2, grandes = destino / 'ronda2', []
    ronda2.mkdir(parents=True)
    shutil.copy(datos / 'ronda2' / 'listas.csv', ronda2)

    def pasar() -> Iterator[Moneda]:
        for x in inventar(datos, semilla):
            if x.nombre in ('BTC', 'ETH'):
                grandes.append(x.velas.loc['2020-01-01':].assign(ticker=x.nombre, volume=1.0, delta=0.0))
            yield x
    guardar_monedas(pasar(), ronda2)
    pd.concat(grandes).to_parquet(destino / 'velas_1h_diseno.parquet')
    (ronda2 / 'origen.json').write_text(json.dumps({'codigo': version_datos()}), encoding='utf-8')
    ronda1 = agregar_indicadores(cargar_velas_diseno(destino))
    return huellas_de_archivos(ronda2), huella_datos(ronda1, ronda1.assign(senal=0))['huella']


def ensayar(datos: Path, semilla: int) -> bool:
    inicio, opciones = time.perf_counter(), sys.argv
    with tempfile.TemporaryDirectory() as t:
        falsos, resultados, ruta = Path(t) / 'datos', Path(t) / 'resultados', Path(t) / 'registro.db'
        shutil.copy(PROYECTO / 'registro.db', ruta)
        huellas = armar_descarga(datos, falsos, semilla)
        correr_ronda3.CARPETA_RESULTADOS, correr_ronda3.RUTA_REGISTRO = resultados, ruta
        correr_ronda3.cargar_historia = functools.partial(cargar_historia, falsos, *huellas)
        correr_ronda3.controles_pendientes = lambda carpeta: []
        print(f"\nSEMILLA {semilla}. Descarga inventada lista a los {time.perf_counter() - inicio:.0f} segundos", flush=True)
        try:
            sys.argv = ['correr_ronda3.py', '--con-datos-reales']
            bien = correr_ronda3.main() == 0 and contar_intentos(ruta) == 39
            print(f"\nLa corrida terminó a los {time.perf_counter() - inicio:.0f} segundos. Ahora, por otro camino:", flush=True)
            bien &= rehacer_mercado.revisar_corrida(falsos, resultados) == 0
            guardados = {r.name: r.read_bytes() for r in resultados.iterdir()}
            shutil.rmtree(resultados)
            with contextlib.redirect_stdout(io.StringIO()) as pantalla:             # una segunda corrida solo los vuelve a escribir
                bien &= correr_ronda3.main() == 1 and 'no se repite' in pantalla.getvalue()
            bien &= {r.name: r.read_bytes() for r in resultados.iterdir()} == guardados and len(guardados) == 6
        finally:
            sys.argv = opciones
    print(f"SEMILLA {semilla}: {'BIEN' if bien else 'MAL'}, {time.perf_counter() - inicio:.0f} segundos", flush=True)
    return bien


def main() -> int:
    opciones, datos = sys.argv[1:], CARPETA_DATOS
    if opciones[:1] == ['--datos']:
        datos, opciones = Path(opciones[1]), opciones[2:]
    return 0 if all([ensayar(datos, int(x)) for x in opciones or ['1']]) else 1


if __name__ == '__main__':
    sys.exit(main())
