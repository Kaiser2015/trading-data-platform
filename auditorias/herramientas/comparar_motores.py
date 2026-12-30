"""
comparar_motores.py — Compara el motor de hoy con el de una versión anterior de GitHub, cifra por cifra y sin margen.

Corre las mismas cuentas con los dos: 1.500 mercados pequeños al azar y tres mercados
inventados completos, con costos normales y altos, con ventas al mínimo, con más riesgo
por operación y con un peso distinto para cada señal. Compara todos los arreglos que
devuelve el motor, no solo la ganancia. No lee datos/ ni escribe en el proyecto.

Uso, desde la carpeta del proyecto, que debe venir de GitHub con su historia (cerca de un minuto):
    python auditorias/herramientas/comparar_motores.py 084e296

084e296 es la última versión antes de que el motor recibiera el peso de cada señal. Con
ella, el programa de ensayo todavía le cambiaba el código al motor al vuelo.
"""
from __future__ import annotations

import pickle
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np

PROYECTO = Path(__file__).resolve().parents[2]


def cuentas() -> Iterator[tuple[str, tuple]]:
    """Nombre y resultado completo de cada cuenta, con el código que esté en la carpeta."""
    import exploracion_ronda3 as r3
    import tests_ronda2
    from cartera import CostosCartera, RiesgoCartera, simular
    for semilla in range(1500):
        m, s, costos, riesgo = tests_ronda2._azar(semilla)
        s = s.drop(columns='peso', errors='ignore')
        yield f'pequeño {semilla}', simular(m, s, costos, riesgo, desde=[0, 0, 57][semilla % 3])
    for semilla in (3, 80_001, 80_120):
        c, g = r3.preparar(*r3.inventar(semilla, 0.027, 1.0)), np.random.default_rng(semilla)
        for nombre, riesgo, costos in (('normal', RiesgoCartera(), CostosCartera()),
                                       ('caro', RiesgoCartera(), CostosCartera().por(1.5)),
                                       ('al mínimo', RiesgoCartera(), CostosCartera(prob_stop_al_minimo=0.5, semilla=4)),
                                       ('más riesgo', RiesgoCartera(por_operacion=0.005), CostosCartera())):
            yield f'{semilla} {nombre}', simular(c.m, c.senales, costos, riesgo)
        for k in range(12):
            peso = np.where(g.random(len(c.senales)) < 0.1 * (k % 3), 0, g.uniform(0, 2, len(c.senales)))
            x = r3.cuenta(c.m, c.senales, peso, desde=[0, c.bordes[r3.primer_mes(c)]][k % 2])
            hechas = x[2] >= 0                              # una señal de peso cero se llamaba de otra forma
            yield f'{semilla} con pesos {k}', (x[0], x[1], x[11], *(a[hechas] for a in x[2:11]))
        yield f'{semilla} cada señal sola', r3.resultados(c.m, c.senales)


def main() -> int:
    if sys.argv[1] == '--guardar':                          # así se llama a sí mismo con el código anterior
        sys.path.insert(0, sys.argv[2])
        Path(sys.argv[3]).write_bytes(pickle.dumps(dict(cuentas())))
        return 0

    def git(*orden: str) -> bytes:
        return subprocess.run(['git', *orden], cwd=PROYECTO, capture_output=True, check=True).stdout
    version, distintas, n = sys.argv[1], [], 0
    with tempfile.TemporaryDirectory() as t:
        for archivo in git('ls-tree', '--name-only', version).decode().split():
            if archivo.endswith('.py'):
                Path(t, archivo).write_bytes(git('show', f'{version}:{archivo}'))
        subprocess.run([sys.executable, __file__, '--guardar', t, str(Path(t) / 'cuentas.pkl')], check=True)
        antes = pickle.loads(Path(t, 'cuentas.pkl').read_bytes())
    sys.path.insert(0, str(PROYECTO))
    for nombre, ahora in cuentas():
        viejo, n = antes.pop(nombre), n + 1
        if len(viejo) != len(ahora) or not all(np.array_equal(a, b, equal_nan=True) for a, b in zip(viejo, ahora)):
            distintas.append(nombre)
    print(f"{n} cuentas con los dos motores: {n - len(distintas)} exactamente iguales. Distintas: {distintas or 'ninguna'}")
    return 1 if distintas or antes else 0


if __name__ == '__main__':
    sys.exit(main())
