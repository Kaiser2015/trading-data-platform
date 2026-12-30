"""
errores_plantados.py — Planta errores en un programa, de a uno, y mira si sus pruebas los notan.

Un error que ninguna prueba nota señala una prueba que falta. No cambia ningún
archivo del proyecto: trabaja en copias temporales, sin la carpeta datos/.

Uso, desde la carpeta del proyecto:
    python auditorias/herramientas/errores_plantados.py                          los del programa de la ronda 3
    python auditorias/herramientas/errores_plantados.py racha peso               solo los que llevan alguna de esas palabras
    python auditorias/herramientas/errores_plantados.py errores_ronda3.json      los del programa con que se ensayaron las reglas

Cada lista dice con qué pruebas se buscan, cuáles van primero en cada archivo y, por cada
error, en qué archivo va, el texto que se cambia y el que lo reemplaza. El texto debe
aparecer una sola vez. Si el programa cambia y ya no aparece, el resultado lo dice.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PROYECTO = AQUI.parents[1]
MAXIMO = 3600                               # segundos por error. Si no termina, también se nota

# Corre las pruebas hasta la primera que falla
BUSCAR = '''
import contextlib, importlib, io, sys
pruebas = importlib.import_module(sys.argv[1])
primero, al_final, se_saltan = (x.split(',') for x in sys.argv[2:5])
nombres = [n for n in vars(pruebas) if n.startswith('test_') and n not in se_saltan]
for nombre in sorted(nombres, key=lambda n: (primero.index(n) if n in primero else len(primero), n in al_final)):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            getattr(pruebas, nombre)()
    except BaseException as e:
        print(f"lo nota {nombre} ({type(e).__name__})")
        break
else:
    print("NINGUNA PRUEBA LO NOTA")
'''


def copiar(destino: Path) -> Path:
    """El código, los documentos, los resultados y el registro. Las fechas se conservan para no compilar el motor cada vez."""
    for archivo in (*PROYECTO.glob('*.py'), PROYECTO / 'registro.db'):
        shutil.copy2(archivo, destino)
    for carpeta in ('docs', 'resultados'):
        shutil.copytree(PROYECTO / carpeta, destino / carpeta)
    return destino


def buscar(lista: dict, error: dict, copia: Path) -> str:
    """Planta un error en una copia, dice qué prueba lo nota y lo quita."""
    archivo = error.get('archivo') or lista['archivo']
    codigo = (PROYECTO / archivo).read_text(encoding='utf-8')
    veces = codigo.count(error['antes'])
    if veces != 1:
        return f"no se plantó: su texto aparece {veces} veces"
    (copia / archivo).write_text(codigo.replace(error['antes'], error['despues']), encoding='utf-8')
    primero = error.get('primero') or lista.get('primero', {}).get(archivo, [])
    orden = [sys.executable, '-c', BUSCAR, Path(error.get('pruebas') or lista['pruebas']).stem,
             *(','.join(x) for x in (primero, lista['al_final'], lista['se_saltan']))]
    try:
        r = subprocess.run(orden, cwd=copia, capture_output=True, text=True, encoding='utf-8', timeout=MAXIMO,
                           env=os.environ | {'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'})
    except subprocess.TimeoutExpired:
        return "lo nota el reloj: las pruebas no terminan"
    finally:
        shutil.copy2(PROYECTO / archivo, copia)
    if r.stdout.strip():
        return r.stdout.strip().splitlines()[-1]
    return f"lo nota el programa mismo, que no corre ({r.stderr.strip().splitlines()[-1]})"


def main() -> int:
    listas = [x for x in sys.argv[1:] if x.endswith('.json')]
    palabras = [x for x in sys.argv[1:] if not x.endswith('.json')]
    lista = json.loads((AQUI / (listas[0] if listas else 'errores_programa_ronda3.json')).read_text(encoding='utf-8'))
    elegidos = [e for e in lista['errores'] if not palabras or any(p in e['nombre'] for p in palabras)]
    cuantos, copias, pasaron = os.cpu_count() or 1, queue.SimpleQueue(), 0
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(cuantos) as grupo:
        for k in range(cuantos):
            Path(t, str(k)).mkdir()
            copias.put(copiar(Path(t, str(k))))

        def uno(error: dict) -> str:
            copia = copias.get()                            # cada error usa una copia que esté libre
            try:
                return buscar(lista, error, copia)
            finally:
                copias.put(copia)
        for error, resultado in zip(elegidos, grupo.map(uno, elegidos)):
            pasaron += not resultado.startswith('lo nota')
            print(f"{error['nombre']}: {resultado}", flush=True)
    print(f"\n{len(elegidos) - pasaron} de {len(elegidos)} se notan")
    return 0


if __name__ == '__main__':
    sys.exit(main())
