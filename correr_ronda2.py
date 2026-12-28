"""
correr_ronda2.py — Módulo 18: la única corrida de la ronda 2 con los datos reales.

Las ocho pruebas están en validacion_ronda2.py. Este programa las corre con los
datos descargados y cuida tres cosas:

  1. Una corrida a la vez. Mientras calcula, aparta registro.db. Si se corta, el
     sistema lo suelta solo.
  2. Primero guarda todo y después lo muestra. El resultado completo y sus
     experimentos entran juntos en registro.db: SQLite los guarda todos o
     ninguno. Si se corta antes, nadie vio un resultado y se puede volver a
     correr. Solo queda anotado que empezó y no terminó.
  3. Con un resultado guardado no corre nunca más, aunque cambie el código. No hay
     ninguna opción para repetirlo. Si se pierden los archivos de resultados/, los
     vuelve a escribir tal como quedaron.

Esto protege de los descuidos. No puede impedir que alguien cambie el programa,
use otro registro u otra copia de la carpeta, o borre a la vez los resultados y
el registro.

Uso, después de que ChatGPT apruebe el motor:
    python correr_ronda2.py --con-datos-reales
"""
from __future__ import annotations

import argparse
import json
import platform
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from registro import _TABLA, RUTA_REGISTRO, contar_intentos
from validacion import CARPETA_RESULTADOS
from validacion_ronda2 import CorridaRechazadaError, cargar_datos, validar, version_completa, ya_validada

VARIANTES_RONDA1 = 17                       # las que ya tenía registro.db antes de esta ronda
NOMBRE = 'ronda2'                           # de la corrida y de sus archivos

# Una fila por cada corrida que empezó a calcular. Si se cortó, `archivos` queda vacío
_TABLA_CORRIDAS = """
CREATE TABLE IF NOT EXISTS corridas (
    numero   INTEGER PRIMARY KEY,
    nombre   TEXT NOT NULL,
    empezo   TEXT NOT NULL,
    version  TEXT NOT NULL,
    archivos TEXT
)"""


def corrida_guardada(ruta: Path) -> tuple[str, dict[str, str]] | None:
    """Fecha y archivos de la corrida que terminó, o None si no hay ninguna."""
    with closing(sqlite3.connect(ruta)) as con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'corridas'").fetchone() is None:
            return None
        fila = con.execute('SELECT empezo, archivos FROM corridas WHERE nombre = ? AND archivos IS NOT NULL', (NOMBRE,)).fetchone()
    return None if fila is None else (fila[0], json.loads(fila[1]))


def _apartar(registro: sqlite3.Connection, ruta: Path) -> None:
    """Empieza a escribir en el registro. Nadie más puede hacerlo hasta que se confirme o el programa se corte.

    Raises:
        CorridaRechazadaError: si otro ya está escribiendo.
    """
    try:
        registro.execute('BEGIN IMMEDIATE')
    except sqlite3.OperationalError as e:
        raise CorridaRechazadaError(f"Hay otra corrida en marcha, u otro programa está usando {ruta} ({e})") from None


def _agregar(con: sqlite3.Connection, experimentos: list[tuple]) -> None:
    """Agrega filas de un registro a otro, tal como están."""
    con.execute(_TABLA)
    con.executemany(f"INSERT INTO experimentos VALUES ({', '.join('?' * len(experimentos[0]))})", experimentos)


def _escribir(carpeta: Path, archivos: dict[str, str]) -> list[str]:
    """Escribe los archivos del resultado. Devuelve un aviso por cada uno que no se pudo escribir."""
    avisos = []
    for nombre, texto in archivos.items():
        try:
            (carpeta / nombre).write_text(texto, encoding='utf-8', newline='\n')
        except OSError as e:
            avisos.append(f"No se pudo escribir {nombre} ({e}). El resultado está en el registro: "
                          "con el mismo comando se vuelve a escribir")
    return avisos


def exigir_primera_corrida(carpeta: Path, ruta: Path) -> None:
    """Se niega si ya hay un resultado, o si el registro no es el que dejó la ronda 1.

    Manda el registro. Los archivos son una segunda señal, por si alguien pone en
    su lugar un registro viejo.

    Raises:
        CorridaRechazadaError: en cualquiera de esos casos.
    """
    if guardada := corrida_guardada(ruta):
        fecha, archivos = guardada
        raise CorridaRechazadaError('\n'.join([
            f"Las ocho pruebas ya se corrieron el {fecha}, y no se repiten. El resultado está en {carpeta}, "
            f"tal como quedó en el registro: {', '.join(archivos)}", *_escribir(carpeta, archivos)]))
    if (hay := sorted(r.name for r in carpeta.glob(f'{NOMBRE}*'))) or ya_validada(ruta):
        raise CorridaRechazadaError(f"Parece que las ocho pruebas ya se corrieron, pero el resultado no está en {ruta}. "
                                    f"Señales: {', '.join(hay) or 'experimentos de esta ronda'}. Pásale este mensaje a Claude")
    if (cuantas := contar_intentos(ruta)) != VARIANTES_RONDA1:
        raise CorridaRechazadaError(f"{ruta} tiene {cuantas} variantes, y en la ronda 1 se probaron {VARIANTES_RONDA1}: "
                                    "no es el del proyecto. Pásale este mensaje a Claude")


def correr_una_vez(carpeta: Path, ruta: Path) -> list[str]:
    """Corre las ocho pruebas, guarda todo y devuelve las líneas que hay que mostrar.

    Las cuentas se anotan en una copia temporal del registro. Al final, los
    experimentos y el resultado pasan juntos al registro de verdad.

    Args:
        carpeta: dónde quedan los archivos del resultado.
        ruta: el registro de experimentos.

    Raises:
        CorridaRechazadaError: si ya hay un resultado, si otra corrida está en
            marcha o si el registro no es el del proyecto.
    """
    if not ruta.exists():                                       # al conectarse, SQLite crearía uno vacío
        raise CorridaRechazadaError(f"Falta {ruta}. Pásale este mensaje a Claude")
    carpeta.mkdir(exist_ok=True)
    with closing(sqlite3.connect(ruta, timeout=0, isolation_level=None)) as registro, tempfile.TemporaryDirectory() as t:
        _apartar(registro, ruta)
        exigir_primera_corrida(carpeta, ruta)
        datos = cargar_datos()

        # Queda anotado que empezó, aunque se corte. Después lo aparta de nuevo, y mira si otra se metió en medio
        registro.execute('PRAGMA busy_timeout = 60000')         # desde aquí, si alguien está leyendo el registro, espera
        fecha, version = f'{datetime.now():%Y-%m-%d a las %H:%M:%S}', version_completa(correr_una_vez)
        registro.execute(_TABLA_CORRIDAS)
        numero = registro.execute('INSERT INTO corridas (nombre, empezo, version) VALUES (?, ?, ?)',
                                  (NOMBRE, fecha, version)).lastrowid
        registro.execute('COMMIT')
        _apartar(registro, ruta)
        exigir_primera_corrida(carpeta, ruta)
        cortadas = [{'empezo': e, 'version': v} for e, v in registro.execute(
            'SELECT empezo, version FROM corridas WHERE nombre = ? AND numero <> ? ORDER BY numero', (NOMBRE, numero))]

        copia, antes = Path(t) / 'registro.db', registro.execute('SELECT * FROM experimentos ORDER BY id').fetchall()
        with closing(sqlite3.connect(copia)) as con, con:
            _agregar(con, antes)
        lineas = [f"Corrida del {fecha}. Python {platform.python_version()}, numpy {np.__version__}, pandas {pd.__version__}",
                  f"Corridas anteriores que no terminaron: {len(cortadas)}. Ninguna guardó ni mostró un resultado",
                  "Cantidades en USDT, sobre una cuenta simulada de 20.000.", "", "TENDENCIA CON 30 MONEDAS"]
        encabezado = len(lineas)

        def anotar(linea: str) -> None:
            lineas.append(linea)
            print(f"  prueba {len(lineas) - encabezado} de 8, calculada", flush=True)
        print("Calculando. El resultado se muestra al final, cuando ya esté guardado.", flush=True)
        informe, curva, diarios = validar(datos, anotar, ruta=copia)
        informe['huellas']['programa'] = version
        informe['corridas_cortadas'] = cortadas
        lineas += [f"  VEREDICTO: {'APRUEBA LAS OCHO' if informe['aprobada'] else 'NO APRUEBA LAS OCHO'} "
                   f"({sum(p['aprobada'] for p in informe['pruebas'])} de 8)",
                   f"  FRENTE A BTC Y ETH: {informe['decision'].upper()}"]
        archivos = {f'{NOMBRE}.txt': '\n'.join(lineas) + '\n',
                    f'{NOMBRE}.json': json.dumps(informe, ensure_ascii=False, indent=2) + '\n',
                    f'{NOMBRE}_curva.csv': curva.resample('1D').last().to_csv(lineterminator='\n'),
                    f'{NOMBRE}_diarios.csv': diarios.to_csv(lineterminator='\n')}

        with closing(sqlite3.connect(copia)) as con:
            nuevos = con.execute('SELECT * FROM experimentos WHERE id > ? ORDER BY id', (antes[-1][0],)).fetchall()
        _agregar(registro, nuevos)
        registro.execute('UPDATE corridas SET archivos = ? WHERE numero = ?', (json.dumps(archivos, ensure_ascii=False), numero))
        registro.execute('COMMIT')
    return lineas + _escribir(carpeta, archivos)


def main() -> int:
    opciones = argparse.ArgumentParser(description="La única corrida de la ronda 2 con los datos reales.", allow_abbrev=False)
    opciones.add_argument('--con-datos-reales', action='store_true', help="corre las ocho pruebas, una sola vez")
    if not opciones.parse_args().con_datos_reales:
        print("Las ocho pruebas de la ronda 2 se corren una sola vez, después de que ChatGPT apruebe el motor.\n"
              "Cuando Claude lo indique: python correr_ronda2.py --con-datos-reales")
        return 1
    try:
        lineas = correr_una_vez(CARPETA_RESULTADOS, RUTA_REGISTRO)
    except CorridaRechazadaError as e:
        print(e)
        return 1
    except BaseException:
        print("La corrida se cortó, pero el resultado quedó guardado: el mismo comando vuelve a escribir sus archivos."
              if corrida_guardada(RUTA_REGISTRO) else
              "La corrida no terminó. No quedó guardado ni se mostró ningún resultado: se puede volver a correr.")
        raise
    print(*lineas, sep='\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
