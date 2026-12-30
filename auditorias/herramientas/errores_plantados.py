"""
errores_plantados.py — Planta errores en un programa, de a uno, y mira si sus pruebas los notan.

Un error que ninguna prueba nota señala una prueba que falta. No cambia ningún
archivo del proyecto: trabaja en una copia temporal.

Uso, desde la carpeta del proyecto:
    python auditorias/herramientas/errores_plantados.py                    los de la ronda 3 (cerca de una hora)
    python auditorias/herramientas/errores_plantados.py sorteo lista       solo los que llevan alguna de esas palabras
    python auditorias/herramientas/errores_plantados.py otra_lista.json    los de otra lista

Cada lista dice en qué archivo se plantan, con qué pruebas se buscan y, por cada
error, el texto que se cambia y el que lo reemplaza. El texto debe aparecer una
sola vez. Si el programa cambia y ya no aparece, el resultado lo dice.

De los 74 de la ronda 3 se notan 73. El otro es la desviación muestral al
normalizar, que no cambia ninguna nota.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PROYECTO = AQUI.parents[1]

# Corre las pruebas hasta la primera que falla
BUSCAR = '''
import importlib, sys
pruebas = importlib.import_module(sys.argv[1])
al_final, se_saltan = (x.split(',') for x in sys.argv[2:4])
nombres = [n for n in vars(pruebas) if n.startswith('test_') and n not in se_saltan]
for nombre in sorted(nombres, key=lambda n: n in al_final):
    try:
        getattr(pruebas, nombre)()
    except Exception as e:
        print(f"lo nota {nombre} ({type(e).__name__})")
        break
else:
    print("NINGUNA PRUEBA LO NOTA")
'''


def buscar(lista: dict, error: dict) -> str:
    """Planta un error en una copia y dice qué prueba lo nota."""
    codigo = (PROYECTO / lista['archivo']).read_text(encoding='utf-8')
    veces = codigo.count(error['antes'])
    if veces != 1:
        return f"no se plantó: su texto aparece {veces} veces"
    with tempfile.TemporaryDirectory() as copia:
        for archivo in PROYECTO.glob('*.py'):
            shutil.copy(archivo, copia)
        Path(copia, lista['archivo']).write_text(codigo.replace(error['antes'], error['despues']), encoding='utf-8')
        orden = [sys.executable, '-c', BUSCAR, Path(lista['pruebas']).stem,
                 ','.join(lista['al_final']), ','.join(lista['se_saltan'])]
        r = subprocess.run(orden, cwd=copia, capture_output=True, text=True, encoding='utf-8',
                           env=os.environ | {'PYTHONUTF8': '1'})
    if r.stdout.strip():
        return r.stdout.strip().splitlines()[-1]
    return f"lo nota el programa mismo, que no corre ({r.stderr.strip().splitlines()[-1]})"


def main() -> int:
    listas = [x for x in sys.argv[1:] if x.endswith('.json')]
    palabras = [x for x in sys.argv[1:] if not x.endswith('.json')]
    lista = json.loads(Path(listas[0] if listas else AQUI / 'errores_ronda3.json').read_text(encoding='utf-8'))
    elegidos = [e for e in lista['errores'] if not palabras or any(p in e['nombre'] for p in palabras)]
    pasaron = 0
    for error in elegidos:
        resultado = buscar(lista, error)
        pasaron += not resultado.startswith('lo nota')
        print(f"{error['nombre']}: {resultado}", flush=True)
    print(f"\n{len(elegidos) - pasaron} de {len(elegidos)} se notan")
    return 0


if __name__ == '__main__':
    sys.exit(main())
