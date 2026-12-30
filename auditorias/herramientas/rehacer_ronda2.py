"""
rehacer_ronda2.py — Rehace las 14 cuentas de la ronda 2 con el motor de hoy, y comprueba que den lo mismo.

Sirve cada vez que cambia cartera.py o validacion_ronda2.py. Usa los datos reales que ya
se vieron, y solo para repetir cuentas que ya se conocen. Con los rendimientos guardados
repite también el intervalo de la diferencia y el límite de la prueba 6b. Trabaja en una
copia de registro.db que se borra al final: no escribe nada en el proyecto ni prueba nada
nuevo.

Uso, desde la carpeta del proyecto (necesita datos/; cerca de dos minutos):
    python auditorias/herramientas/rehacer_ronda2.py
    python auditorias/herramientas/rehacer_ronda2.py otra/carpeta/datos
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

PROYECTO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROYECTO))

from cartera import CostosCartera, RiesgoCartera, correr_experimento_cartera, version_cartera  # noqa: E402
from descarga import CARPETA_DATOS  # noqa: E402
from registro import contar_intentos, leer_registro  # noqa: E402
from validacion_ronda2 import (COMPARACION, ESTRATEGIA, PRINCIPAL, Variante, cargar_datos,  # noqa: E402
                               intervalo_diferencia, sharpe_de, sortear_meses, suerte_maxima)


def main() -> int:
    datos = cargar_datos(Path(sys.argv[1]) if len(sys.argv) > 1 else CARPETA_DATOS)
    m, guardadas = datos.mercado, leer_registro(PROYECTO / 'registro.db').query('estrategia == @ESTRATEGIA')
    guardadas = guardadas[~guardadas['datos'].str.contains('"simulado_desde": "2022')]        # sin las de la ronda 3
    diarios = pd.read_csv(PROYECTO / 'resultados' / 'ronda2_diarios.csv', index_col=0, float_precision='round_trip')
    peor, distintas = 0.0, []
    with tempfile.TemporaryDirectory() as t:
        copia = Path(t) / 'registro.db'
        shutil.copy(PROYECTO / 'registro.db', copia)
        antes = contar_intentos(copia)
        for fila in guardadas.itertuples():
            p, riesgo, costos, de = (json.loads(x) for x in (fila.parametros, fila.riesgo, fila.costos, fila.datos))
            v = Variante('', p['monedas'], p['velas_entrada'], p['velas_salida'], riesgo['multiplo_atr'])
            periodo = {'desde': m.hora(pd.Timestamp(de.get('simulado_desde', de['desde']))),
                       'hasta': m.hora(pd.Timestamp(de['hasta'])) + 1}
            r, numero = correr_experimento_cartera(m, datos.senales(v), fila.estrategia, fila.hipotesis, p, CostosCartera(**costos),
                                                   RiesgoCartera(**riesgo), ruta=copia, **periodo)
            nueva = leer_registro(copia).set_index('id').loc[numero]
            a, b = (json.loads(x)['CUENTA'] for x in (fila.metricas, nueva['metricas']))
            cifras = [k for k, x in a.items() if isinstance(x, (int, float))]
            peor = max(peor, *(abs(a[k] - b[k]) for k in cifras))
            iguales = (np.isclose(a[k], b[k], rtol=1e-12) if k in cifras else a[k] == b[k] for k in a)
            bien = json.loads(nueva['datos'])['entrada'] == de['entrada'] and a.keys() == b.keys() and all(iguales)
            # Las dos que se comparan tienen además sus rendimientos de cada día en el resultado
            entera = periodo == {'desde': 0, 'hasta': len(m.horas)} and costos == json.loads(guardadas.iloc[0]['costos'])
            for nombre, suya in (('principal', PRINCIPAL), ('comparación', COMPARACION)):
                if entera and p == suya.parametros and riesgo['multiplo_atr'] == suya.multiplo_atr:
                    bien &= np.array_equal(sharpe_de(r.curva['capital'])[1], diarios[nombre])
            distintas += [] if bien else [fila.id]
            print(f"  #{fila.id}: {b['capital_final']:,.2f} USDT, {b['num_operaciones']} operaciones: "
                  f"{'igual' if bien else 'DISTINTA'}", flush=True)
        despues = contar_intentos(copia)
    print(f"Motor {version_cartera()}. {len(guardadas) - len(distintas)} de {len(guardadas)} iguales. "
          f"La mayor diferencia es de {peor:.1e}. Variantes en el registro: {antes} antes y {despues} después")

    # Lo que se calcula con los rendimientos de cada día
    informe = json.loads((PROYECTO / 'resultados' / 'ronda2.json').read_text(encoding='utf-8'))
    dias, sorteos = pd.DatetimeIndex(diarios.index), sortear_meses(71)
    diferencia = intervalo_diferencia(diarios['principal'].to_numpy(), diarios['comparación'].to_numpy(), dias, sorteos)
    suerte = suerte_maxima(diarios.to_numpy(), dias, sorteos) * 365 ** 0.5
    iguales = (np.allclose(diferencia['intervalo'], informe['comparacion']['diferencia_sharpe_95']['intervalo'], rtol=1e-12)
               and np.isclose(suerte, informe['sharpe_de_la_suerte'], rtol=1e-12))
    print(f"El intervalo de la diferencia y el límite de la prueba 6b: {'iguales' if iguales else 'DISTINTOS'}")
    return 1 if distintas or len(guardadas) != 14 or despues != antes or not iguales else 0


if __name__ == '__main__':
    sys.exit(main())
