"""
ensayo_ronda3.py — Módulo 22: los dos controles que pasa el programa antes de la auditoría.

Están en «Orden de trabajo», en docs/HIPOTESIS_RONDA3.md, y solo usan mercados
inventados:

  1. Da lo mismo que exploracion_ronda3.py, mercado por mercado, en los primeros 40
     de cada escenario. Ese programa se escribió antes y con otro código, y de él
     salió la tabla con que se aprobaron las reglas.
  2. En 800 mercados reservados, 400 sin tendencias y 400 con datos de otro mercado,
     salen como máximo 29 mejoras demostradas en cada grupo. Si salen más, se busca
     la causa. No se cambia ningún límite.

Los reservados se corren con el programa ya terminado y subido a GitHub. Si después
una auditoría obliga a cambiarlo, se corren otra vez los mismos, y las dos corridas
quedan guardadas (acuerdo del 30 de diciembre de 2026).

Uso (no usa datos reales ni escribe en registro.db; con numba y dos núcleos, unas dos horas):
    python ensayo_ronda3.py --igual         el primer control: 280 mercados
    python ensayo_ronda3.py --reservados    el segundo: los 800. Pide que el primero haya pasado
    python ensayo_ronda3.py mucho 2         dos mercados de un escenario, para mirar cómo funciona

Si se interrumpe, vuelve a correrlo: sigue donde iba, mientras no cambie el código.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

import exploracion_ronda3 as ensayo
from descarga_ronda2 import PUESTOS_GUARDADOS
from modelo_ronda3 import APRENDE, DATOS, FIN, Historia, Numeros, armar_historia, exigir_datos_finitos, siete_datos
from monedas import GRANDES, listas_mensuales, resumir_por_dia, separar_monedas
from validacion import CARPETA_RESULTADOS
from validacion_ronda2 import es_positivo, version_completa
from validacion_ronda3 import redactar, validar

IGUALES = 40                                # mercados de cada escenario que se comparan con el ensayo
RESERVADOS = range(90_000, 90_400)          # nadie los corre antes de tener el programa terminado
GRUPOS = ('sin tendencias', 'otro mercado')
MAXIMO = 29                                 # mejoras demostradas que se aceptan en cada grupo de 400
MARGEN_IGUAL = 1e-9                         # el redondeo entre dos programas distintos
ARCHIVO_IGUAL, ARCHIVO_RESERVADOS = 'ensayo_ronda3_igual.json', 'ensayo_ronda3_reservados.json'

# Lo que calcula el ensayo y este programa no: una medida que las reglas no piden, y los tercios según el dato del que de
# verdad depende cada mercado inventado, que no son del modelo
SOLO_DEL_ENSAYO = {'escenario', 'semilla', 'giros_por_hora_superados', 'dato_bajo', 'dato_medio', 'dato_alto'}


# =============================================================================
# UN MERCADO INVENTADO
# =============================================================================

def historia_inventada(velas: dict[str, pd.DataFrame]) -> Historia:
    """Hace con velas inventadas lo mismo que descarga_ronda2 y validacion_ronda3 con las reales."""
    monedas = [x for nombre, v in velas.items() for x in separar_monedas(nombre, v, FIN)]
    listas = listas_mensuales(resumir_por_dia(monedas), pd.date_range(APRENDE, FIN, freq='MS'), PUESTOS_GUARDADOS)
    return armar_historia(monedas, listas)


def _dato_visible(h: Historia, z: np.ndarray) -> np.ndarray:
    """El dato del que depende la fuerza de cada mercado, con una fila por moneda de `h`. La segunda M31 usa el de M31."""
    def fila(nombre: str) -> int:
        nombre = nombre.split('.')[0]
        return GRANDES.index(nombre) if nombre in GRANDES else int(nombre[1:])
    return z[[fila(nombre) for nombre in h.mercado.monedas]]


def armar_caso(escenario: str, semilla: int) -> tuple[Historia, Callable[[Numeros], np.ndarray]]:
    """Un mercado inventado, y cómo se miden ahí los siete datos de cada señal."""
    fuerza, depende_de, cambia, presta, _ = ensayo.ESCENARIOS[escenario]
    velas, z = ensayo.inventar(semilla, fuerza, depende_de, cambia)
    h = historia_inventada(velas)
    fuente, moneda, hora = h, h.senales['moneda'].to_numpy(), h.senales['enciende'].to_numpy()
    if presta:
        velas, z = ensayo.inventar(semilla + ensayo.OTRO_MERCADO, fuerza, depende_de, cambia)
        fuente = historia_inventada(velas)
        este, otro = (SimpleNamespace(m=x.mercado, senales=x.senales, enciende=x.senales['enciende'].to_numpy(),
                                      puestos=x.puestos, meses=x.meses) for x in (h, fuente))
        moneda = ensayo.monedas_en(este, otro, semilla if presta == 'al azar' else None)

    def medir(n: Numeros) -> np.ndarray:
        datos = siete_datos(fuente, n, moneda, hora)
        if z is not None:                                   # el dato que sí sirve ocupa el lugar del volumen
            datos[:, DATOS.index('volumen')] = _dato_visible(fuente, z)[moneda, hora // 24]
            exigir_datos_finitos(fuente, datos, moneda, hora)
        return datos
    return h, medir


def ensayar(tarea: tuple[str, int]) -> dict:
    """La primera etapa completa en un mercado inventado, con un registro propio que se borra al final."""
    escenario, semilla = tarea
    h, medir = armar_caso(escenario, semilla)
    with tempfile.TemporaryDirectory() as t:
        informe, _ = validar(h, lambda _: None, ruta=Path(t) / 'registro.db', medir=medir)
    return {'escenario': escenario, 'semilla': semilla, **informe}


# =============================================================================
# EL PRIMER CONTROL: LO MISMO QUE EL ENSAYO
# =============================================================================

def con_sus_nombres(r: dict) -> dict:
    """Las cifras de validar() con los nombres que les da exploracion_ronda3.py."""
    c = r['cifras']
    iguales = ('sharpe_sin_notas', 'sharpe_con_notas', 'limite_inferior', 'limite_superior', 'giros_superados',
               'mejora_con_costos', 'ganancia', 'ganancia_con_costos', 'riesgo_pedido', 'riesgo_concedido',
               'mejora_sin_tres_meses', 'aciertos_superados', 'cerradas_en_2022', 'ejemplos_en_2022', 'senales')
    return {**{k: c[k] for k in iguales}, 'decision': r['decision'],
            'variantes_que_mejoran': sum(map(es_positivo, c['mejoras'].values())),
            'parada': bool(c['parada']), 'parada_con_costos': bool(c['parada_con_costos']),
            'cambios_en_la_hora_superados': c['repartos_superados'],
            **dict(zip(('tercio_bajo', 'tercio_medio', 'tercio_alto'), c['tercios'] or [None] * 3))}


def distintas(mia: dict, suya: dict) -> dict[str, list]:
    """Las cifras que no coinciden, cada una con sus dos valores. También las que falten en un lado."""
    def iguales(a: object, b: object) -> bool:
        if isinstance(a, float) and isinstance(b, float):
            return math.isclose(a, b, rel_tol=MARGEN_IGUAL, abs_tol=MARGEN_IGUAL)
        return type(a) is type(b) and a == b
    nombres = sorted((mia.keys() | suya.keys()) - SOLO_DEL_ENSAYO)
    return {k: [mia.get(k), suya.get(k)] for k in nombres if k not in mia or k not in suya or not iguales(mia[k], suya[k])}


def comparar(tarea: tuple[str, int]) -> dict:
    """Corre un mercado y lo compara con lo que guardó el ensayo."""
    filas = json.loads((CARPETA_RESULTADOS / 'exploracion_ronda3.json').read_text(encoding='utf-8'))
    suya = next(f for f in filas if (f['escenario'], f['semilla']) == tarea)
    r = ensayar(tarea)
    mia = con_sus_nombres(r)
    return {**{k: r[k] for k in ('escenario', 'semilla', 'decision')},
            'comparadas': len(mia), 'distintas': distintas(mia, suya)}


def resumir_iguales(filas: list[dict]) -> dict:
    malos = [[f['escenario'], f['semilla']] for f in filas if f['distintas']]
    return {'mercados': len(filas), 'iguales': len(filas) - len(malos), 'distintos': malos, 'pasa': not malos}


# =============================================================================
# EL SEGUNDO CONTROL: LOS 800 RESERVADOS
# =============================================================================

def medir_reservado(tarea: tuple[str, int]) -> dict:
    """Lo que decide en un mercado reservado, y todas sus cifras."""
    r = ensayar(tarea)
    return {k: r[k] for k in ('escenario', 'semilla', 'decision', 'sigue_a_las_ocho_pruebas', 'condiciones', 'segunda_pregunta',
                              'cifras')}


def resumir_reservados(filas: list[dict]) -> dict:
    """Cuántas mejoras demostradas salen en cada grupo, y si alguno pasa de 29."""
    r = {}
    for grupo in GRUPOS:
        suyas = [f for f in filas if f['escenario'] == grupo]
        r[grupo] = {'mercados': len(suyas), **{d: sum(f['decision'] == d for f in suyas)
                                               for d in ('mejora demostrada', 'mejora sin demostrar', 'no mejora')},
                    'seguirian_a_las_ocho_pruebas': sum(f['sigue_a_las_ocho_pruebas'] for f in suyas)}
    return {**r, 'maximo': MAXIMO, 'pasa': all(x['mejora demostrada'] <= MAXIMO for x in r.values())}


def _archivo_de_reservados(carpeta: Path, version: str) -> Path:
    """Dónde va esta corrida. La de otra versión del código no se borra: la nueva queda al lado, numerada."""
    base = carpeta / ARCHIVO_RESERVADOS
    for k in count(1):
        ruta = base if k == 1 else base.with_stem(f'{base.stem}_{k}')
        if not ruta.exists() or json.loads(ruta.read_text(encoding='utf-8'))['version'] == version:
            return ruta


# =============================================================================
# CORRERLOS
# =============================================================================

def tareas_iguales() -> list[tuple[str, int]]:
    return [(e, s) for e in ensayo.ESCENARIOS for s in range(ensayo.PRIMERA_SEMILLA, ensayo.PRIMERA_SEMILLA + IGUALES)]


def tareas_reservadas() -> list[tuple[str, int]]:
    """Primero uno de cada grupo, y así hasta el final."""
    return [(e, s) for s in RESERVADOS for e in GRUPOS]


def _correr(funcion: Callable[[tuple[str, int]], dict], tareas: list[tuple[str, int]], resumir: Callable[[list[dict]], dict],
            ruta: Path) -> dict:
    """Corre los mercados que falten, guarda cada uno al terminar y devuelve el resumen.

    El archivo lleva un mercado por línea, y no depende de cuándo ni de cuántas veces
    se corra: dos corridas del mismo código deben dejarlo igual.
    """
    version, inicio = version_completa(ensayar), time.perf_counter()
    previo = json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    filas = previo['mercados'] if previo.get('version') == version else []
    if [(f['escenario'], f['semilla']) for f in filas] != tareas[:len(filas)]:
        filas = []                                          # no son los mercados que tocan: se corren todos

    def guardar() -> None:
        encabezado = json.dumps({'version': version, 'completo': len(filas) == len(tareas), 'resumen': resumir(filas)},
                                ensure_ascii=False, allow_nan=False)
        lineas = ',\n'.join(json.dumps(f, ensure_ascii=False, allow_nan=False) for f in filas)
        parcial = ruta.with_suffix('.parcial')
        parcial.write_text(f'{encabezado[:-1]},\n"mercados": [\n{lineas}\n]}}\n', encoding='utf-8', newline='\n')
        parcial.replace(ruta)                               # si se corta justo al escribir, lo anterior sigue entero
    with ProcessPoolExecutor() as grupo:
        for f in grupo.map(funcion, tareas[len(filas):]):
            filas.append(f)
            aviso = f". DISTINTAS: {f['distintas']}" if f.get('distintas') else ''
            print(f"  {len(filas)} de {len(tareas)}, a los {time.perf_counter() - inicio:.0f} segundos: "
                  f"{f['escenario']} {f['semilla']}, {f['decision']}{aviso}", flush=True)
            guardar()
    guardar()
    print(json.dumps(resumir(filas), ensure_ascii=False, indent=2))
    return resumir(filas)


def _pendiente(nombre: str, ruta: Path, version: str) -> list[str]:
    """Por qué un control todavía no sirve. Vacío si pasó con esta versión del código."""
    r = json.loads(ruta.read_text(encoding='utf-8')) if ruta.exists() else {}
    if r.get('version') != version:
        return [f'{nombre} no se ha corrido con esta versión del código']
    return [] if r['completo'] and r['resumen']['pasa'] else [f"{nombre} no {'pasó' if r['completo'] else 'terminó'}"]


def controles_pendientes(carpeta: Path = CARPETA_RESULTADOS) -> list[str]:
    """Qué falta para poder usar los datos reales. Vacío si los dos controles pasaron con esta misma versión del código."""
    version = version_completa(ensayar)
    return [*_pendiente('el primer control (--igual)', carpeta / ARCHIVO_IGUAL, version),
            *_pendiente('el segundo control (--reservados)', _archivo_de_reservados(carpeta, version), version)]


def main() -> int:
    CARPETA_RESULTADOS.mkdir(exist_ok=True)
    if sys.argv[1:] == ['--igual']:
        r = _correr(comparar, tareas_iguales(), resumir_iguales, CARPETA_RESULTADOS / ARCHIVO_IGUAL)
        print("Da lo mismo que el ensayo." if r['pasa'] else "No da lo mismo que el ensayo: hay que buscar la causa.")
        return 0 if r['pasa'] else 1
    if sys.argv[1:] == ['--reservados']:
        version = version_completa(ensayar)
        if falta := _pendiente('el primer control (--igual)', CARPETA_RESULTADOS / ARCHIVO_IGUAL, version):
            print(f"Los mercados reservados no se tocan todavía: {falta[0]}")
            return 1
        ruta = _archivo_de_reservados(CARPETA_RESULTADOS, version)
        r = _correr(medir_reservado, tareas_reservadas(), resumir_reservados, ruta)
        print("Pasa el control." if r['pasa'] else "Salta la alarma: hay que buscar la causa, sin cambiar ningún límite.")
        return 0 if r['pasa'] else 1
    if len(sys.argv) == 3 and sys.argv[1] in ensayo.ESCENARIOS and sys.argv[2].isdigit():
        for semilla in range(ensayo.PRIMERA_SEMILLA, ensayo.PRIMERA_SEMILLA + int(sys.argv[2])):
            r = ensayar((sys.argv[1], semilla))
            print(f"\n{sys.argv[1]}, mercado {semilla}", *redactar(r), sep='\n')
        return 0
    print(__doc__.partition('Uso')[2].join(['Uso', '']))
    return 1


if __name__ == '__main__':
    sys.exit(main())
