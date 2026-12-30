"""
cortes_al_azar.py — Mata correr_ronda3.py en momentos al azar, y comprueba que quede guardado todo o nada.

Usa el programa de verdad, con datos, cuentas y registro de mentira, en carpetas
temporales. No lee datos/ ni escribe en el proyecto. La mitad de los cortes caen en
cualquier momento, y la otra mitad, cerca del final, que es cuando guarda y muestra.
Después de cada corte mira:

  - Si el resultado no quedó guardado: no hay archivos, el registro tiene las 27
    variantes de antes y la pantalla no alcanzó a mostrar ninguna cifra.
  - Si quedó guardado: el registro tiene las 39, y los archivos que haya están enteros.
  - En los dos casos, correrlo otra vez termina bien: calcula, o solo escribe los archivos.

También lanza seis copias a la vez, y comprueba que calcule una sola.

Uso, desde la carpeta del proyecto (solo en Linux o macOS; unos siete minutos):
    python auditorias/herramientas/cortes_al_azar.py 600
"""
from __future__ import annotations

import contextlib
import io
import multiprocessing
import os
import signal
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import correr_ronda3  # noqa: E402
import tests_ronda2 as t2  # noqa: E402
import tests_ronda3 as t3  # noqa: E402
from registro import contar_intentos  # noqa: E402

COPIAR = multiprocessing.get_context('fork')            # cada copia empieza con todo ya cargado
PAUSA = 0.004                                           # segundos entre un paso y otro: las cuentas de mentira no tardan nada


def preparar(carpeta: Path) -> Path:
    """Un registro como el que dejó la ronda 2."""
    ruta = carpeta / 'registro.db'
    t2._anotar_de_mentira(ruta, 27, 'anteriores')
    with contextlib.closing(sqlite3.connect(ruta)) as con, con:
        con.execute(correr_ronda3._TABLA_CORRIDAS)
        con.execute("INSERT INTO corridas (nombre, empezo, version, archivos) VALUES ('ronda2', 'ayer', 'x', '{}')")
    return ruta


def correr(carpeta: Path, calculos: Path | None = None) -> int:
    """correr_ronda3.main() con todo de mentira, salvo cómo guarda y muestra."""
    def validar(historia, avisar, *, ruta: Path) -> tuple:
        if calculos:
            with calculos.open('a') as f:
                f.write('x')
        salida = t3._validacion_de_mentira(historia, lambda x: (time.sleep(PAUSA), avisar(x)), ruta=ruta)
        time.sleep(PAUSA)
        return salida
    for nombre, x in {'CARPETA_RESULTADOS': carpeta / 'resultados', 'RUTA_REGISTRO': carpeta / 'registro.db', 'validar': validar,
                      'cargar_historia': lambda: time.sleep(PAUSA), 'redactar': lambda r: [r['secreto']],
                      'controles_pendientes': lambda carpeta: []}.items():
        setattr(correr_ronda3, nombre, x)
    sys.argv = ['correr_ronda3.py', '--con-datos-reales']
    return correr_ronda3.main()


def copia(carpeta: Path, pantalla: Path, calculos: Path | None = None) -> None:
    """Lo que hace cada copia del programa: correr, escribiendo en su propia pantalla."""
    with pantalla.open('w', encoding='utf-8', buffering=1) as f, contextlib.redirect_stdout(f):
        sys.exit(correr(carpeta, calculos))


def revisar(carpeta: Path, pantalla: Path) -> bool:
    """Si el resultado quedó guardado. Falla si quedó algo a medias."""
    ruta, resultados = carpeta / 'registro.db', carpeta / 'resultados'
    with contextlib.closing(sqlite3.connect(ruta)) as con:
        assert con.execute('PRAGMA integrity_check').fetchone() == ('ok',)
    guardada, archivos = correr_ronda3.corrida_guardada(ruta), t2._hay(resultados)
    if guardada is None:
        assert not archivos and contar_intentos(ruta) == 27 and t3.SECRETO not in pantalla.read_text(encoding='utf-8')
    else:
        # Uno a medio escribir se puede cortar, y el mismo comando lo vuelve a escribir entero (se comprueba abajo)
        assert contar_intentos(ruta) == 39 and set(archivos) <= set(guardada[1]) == set(t3.ARCHIVOS)
    with contextlib.redirect_stdout(io.StringIO()):
        assert correr(carpeta) == (0 if guardada is None else 1)
    buenos = correr_ronda3.corrida_guardada(ruta)[1]
    assert {n: (resultados / n).read_text(encoding='utf-8') for n in t2._hay(resultados)} == buenos and contar_intentos(ruta) == 39
    return guardada is not None


def main() -> int:
    veces, g, guardadas = int(sys.argv[1]) if len(sys.argv) > 1 else 600, np.random.default_rng(0), 0
    with tempfile.TemporaryDirectory() as t:                            # cuánto tarda sin cortarla
        preparar(Path(t))
        inicio = time.perf_counter()
        p = COPIAR.Process(target=copia, args=(Path(t), Path(t) / 'pantalla.txt'))
        p.start()
        p.join()
        dura = time.perf_counter() - inicio
        assert p.exitcode == 0
    for k in range(veces):
        with tempfile.TemporaryDirectory() as t:
            preparar(Path(t))
            p = COPIAR.Process(target=copia, args=(Path(t), Path(t) / 'pantalla.txt'))
            p.start()
            time.sleep(dura * g.uniform(0.8 if k % 2 else 0, 1.05))
            if p.is_alive():
                os.kill(p.pid, signal.SIGKILL)
            p.join()
            Path(t, 'pantalla.txt').touch()                             # si murió antes de abrirla
            guardadas += revisar(Path(t), Path(t) / 'pantalla.txt')
    print(f"{veces} cortes: en {guardadas} ya había terminado de guardar, y en {veces - guardadas} no. Nunca quedó nada a medias")
    for _ in range(10):
        with tempfile.TemporaryDirectory() as t:
            preparar(Path(t))
            calculos = Path(t) / 'calculos.txt'
            varias = [COPIAR.Process(target=copia, args=(Path(t), Path(t) / f'pantalla_{k}.txt', calculos)) for k in range(6)]
            for p in varias:
                p.start()
            for p in varias:
                p.join()
            assert sorted(p.exitcode for p in varias) == [0, 1, 1, 1, 1, 1] and calculos.read_text() == 'x'
            assert contar_intentos(Path(t) / 'registro.db') == 39
    print("Diez veces, seis copias a la vez: siempre calculó una sola")
    return 0


if __name__ == '__main__':
    sys.exit(main())
