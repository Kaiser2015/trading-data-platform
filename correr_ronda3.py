"""
correr_ronda3.py — Módulo 21: la única corrida de la primera etapa de la ronda 3 con los datos reales.

Lo que decide está en validacion_ronda3.py. Este programa lo corre con los datos
descargados y cuida lo mismo que correr_ronda2.py, que ya se auditó:

  1. Una corrida a la vez. Mientras calcula, aparta registro.db. Si se corta, el
     sistema lo suelta solo.
  2. Primero guarda todo y después lo muestra. El resultado completo y sus
     experimentos entran juntos en registro.db: SQLite los guarda todos o
     ninguno. Mientras calcula solo dice por cuál paso va.
  3. Con un resultado guardado no corre nunca más, aunque cambie el código. Si se
     pierden los archivos de resultados/, los vuelve a escribir tal como quedaron.

Además no empieza si los dos controles de ensayo_ronda3.py no pasaron con esta misma
versión del código, ni si el registro no es el del proyecto: 27 variantes y la corrida
de la ronda 2 guardada. Al terminar debe haber 39.

Si una regla detiene el programa, nadie ve ninguna cifra: solo la causa.

Uso, después de que ChatGPT apruebe el programa:
    python correr_ronda3.py --con-datos-reales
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

from correr_ronda2 import _TABLA_CORRIDAS, _agregar, _apartar, _escribir
from ensayo_ronda3 import controles_pendientes
from registro import RUTA_REGISTRO, contar_intentos
from validacion import CARPETA_RESULTADOS
from validacion_ronda2 import CorridaRechazadaError, version_completa, ya_validada
from validacion_ronda3 import ESTRATEGIA, NUEVAS, cargar_historia, redactar, validar

NOMBRE = 'ronda3'                           # de la corrida y de sus archivos
ANTERIOR = 'ronda2'                         # la corrida que ya debe estar en el registro
VARIANTES_ANTES = 27                        # las de las rondas 1 y 2
PASOS = 7                                   # cuántas veces avisa validar()


def corrida_guardada(ruta: Path, nombre: str = NOMBRE) -> tuple[str, dict[str, str]] | None:
    """Fecha y archivos de la corrida que terminó, o None si no hay ninguna."""
    with closing(sqlite3.connect(ruta)) as con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'corridas'").fetchone() is None:
            return None
        fila = con.execute('SELECT empezo, archivos FROM corridas WHERE nombre = ? AND archivos IS NOT NULL',
                           (nombre,)).fetchone()
    return None if fila is None else (fila[0], json.loads(fila[1]))


def exigir_primera_corrida(carpeta: Path, ruta: Path) -> None:
    """Se niega si ya hay un resultado, o si el registro no es el que dejó la ronda 2.

    Manda el registro. Los archivos son una segunda señal, por si alguien pone en
    su lugar un registro viejo.

    Raises:
        CorridaRechazadaError: en cualquiera de esos casos.
    """
    if guardada := corrida_guardada(ruta):
        fecha, archivos = guardada
        raise CorridaRechazadaError('\n'.join([
            f"La primera etapa de la ronda 3 ya se corrió el {fecha}, y no se repite. El resultado está en {carpeta}, "
            f"tal como quedó en el registro: {', '.join(archivos)}", *_escribir(carpeta, archivos)]))
    if (hay := sorted(r.name for r in carpeta.glob(f'{NOMBRE}*'))) or ya_validada(ruta, ESTRATEGIA):
        raise CorridaRechazadaError(f"Parece que la primera etapa ya se corrió, pero el resultado no está en {ruta}. "
                                    f"Señales: {', '.join(hay) or 'experimentos de esta ronda'}. Pásale este mensaje a Claude")
    if (cuantas := contar_intentos(ruta)) != VARIANTES_ANTES or not corrida_guardada(ruta, ANTERIOR):
        raise CorridaRechazadaError(f"{ruta} tiene {cuantas} variantes, y tras la ronda 2 deben ser {VARIANTES_ANTES}, "
                                    "con el resultado de esa ronda guardado: no es el del proyecto. "
                                    "Pásale este mensaje a Claude")


def correr_una_vez(carpeta: Path, ruta: Path) -> list[str]:
    """Corre la primera etapa, guarda todo y devuelve las líneas que hay que mostrar.

    Las cuentas se anotan en una copia temporal del registro. Al final, los
    experimentos y el resultado pasan juntos al registro de verdad.

    Args:
        carpeta: dónde quedan los archivos del resultado.
        ruta: el registro de experimentos.

    Raises:
        CorridaRechazadaError: si ya hay un resultado, si otra corrida está en
            marcha, si falta algún control o si el registro no es el del proyecto.
        ValueError, RuntimeError: si una regla detiene el programa.
    """
    if not ruta.exists():                                       # al conectarse, SQLite crearía uno vacío
        raise CorridaRechazadaError(f"Falta {ruta}. Pásale este mensaje a Claude")
    carpeta.mkdir(exist_ok=True)
    with closing(sqlite3.connect(ruta, timeout=0, isolation_level=None)) as registro, tempfile.TemporaryDirectory() as t:
        _apartar(registro, ruta)
        exigir_primera_corrida(carpeta, ruta)
        if faltan := controles_pendientes(carpeta):
            raise CorridaRechazadaError(f"Todavía no se pueden usar los datos reales: {'; '.join(faltan)}")
        historia = cargar_historia()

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
        hechos: list[str] = []

        def avisar(paso: str) -> None:
            hechos.append(paso)
            print(f"  {len(hechos)} de {PASOS}: {paso}", flush=True)
        print("Calculando. El resultado se muestra al final, cuando ya esté guardado.", flush=True)
        informe, tablas = validar(historia, avisar, ruta=copia)
        if (cuantas := informe['variantes_en_el_registro']) != VARIANTES_ANTES + NUEVAS:
            raise RuntimeError(f"el registro queda con {cuantas} variantes, y las reglas cuentan {VARIANTES_ANTES + NUEVAS}")
        informe['huellas']['programa'] = version
        informe['corridas_cortadas'] = cortadas
        lineas = [f"Corrida del {fecha}. "
                  f"Python {platform.python_version()}, numpy {np.__version__}, pandas {pd.__version__}",
                  f"Corridas anteriores que no terminaron: {len(cortadas)}. Ninguna guardó ni mostró un resultado",
                  *redactar(informe), "",
                  f"Lo que se aprendió cada mes está en {NOMBRE}_meses.csv, y el detalle de cada señal, en {NOMBRE}_senales.csv"]
        archivos = {f'{NOMBRE}.txt': '\n'.join(lineas) + '\n',
                    f'{NOMBRE}.json': json.dumps(informe, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                    **{f'{NOMBRE}_{nombre}.csv': tabla.to_csv(index=nombre in ('curva', 'diarios'), lineterminator='\n')
                       for nombre, tabla in tablas.items()}}

        with closing(sqlite3.connect(copia)) as con:
            nuevos = con.execute('SELECT * FROM experimentos WHERE id > ? ORDER BY id', (antes[-1][0],)).fetchall()
        _agregar(registro, nuevos)
        registro.execute('UPDATE corridas SET archivos = ? WHERE numero = ?',
                         (json.dumps(archivos, ensure_ascii=False), numero))
        registro.execute('COMMIT')
    return lineas + _escribir(carpeta, archivos)


def main() -> int:
    opciones = argparse.ArgumentParser(description="La única corrida de la primera etapa de la ronda 3 con los datos reales.",
                                       allow_abbrev=False)
    opciones.add_argument('--con-datos-reales', action='store_true', help="corre la primera etapa, una sola vez")
    if not opciones.parse_args().con_datos_reales:
        print("La primera etapa de la ronda 3 se corre una sola vez, después de que ChatGPT apruebe el programa.\n"
              "Cuando Claude lo indique: python correr_ronda3.py --con-datos-reales")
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
