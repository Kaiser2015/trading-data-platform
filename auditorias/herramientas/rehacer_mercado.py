"""
rehacer_mercado.py — Rehace un mercado inventado de la ronda 3 siguiendo solo docs/HIPOTESIS_RONDA3.md.

Todo lo que decide se calcula aquí otra vez, con otro código, y se compara con lo
que da exploracion_ronda3.ensayar: la moneda que presta los datos, las notas, las
cuentas, el Sharpe, el intervalo, los giros, las variantes y lo que se informa.

Lo que no se reescribe: el inventor de mercados, las listas y las señales, que son
de la ronda 2, y el sorteo de los meses. Los siete datos se comprueban en 25 señales
al azar, desde las velas, con la segunda versión que está en tests_ronda3.py. Los
giros y las variantes usan el motor rápido, comprobado antes contra el lento.

Uso, desde la carpeta del proyecto (cerca de un minuto por mercado, con numba):
    python auditorias/herramientas/rehacer_mercado.py "otro mercado:80012" mucho:80003
"""
from __future__ import annotations

import inspect
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import exploracion_ronda3 as r3  # noqa: E402
import tests_ronda2  # noqa: E402
import tests_ronda3  # noqa: E402
from cartera import CostosCartera, RiesgoCartera  # noqa: E402
from monedas import separar_monedas  # noqa: E402
from validacion_ronda2 import FIN, sortear_meses  # noqa: E402

DIAS = pd.date_range('2022-01-01', '2025-11-30')
MES = ((DIAS.year - 2022) * 12 + DIAS.month - 1).to_numpy()
NORMALES = {'corta': 30, 'larga': 90, 'racha': 20, 'freno': 300, 'tope': 5}
VARIANTES = [('corta', 24), ('corta', 36), ('larga', 72), ('larga', 108), ('racha', 16), ('racha', 24), ('freno', 240),
             ('freno', 360), ('tope', 4), ('tope', 6)]


def _motor_lento():
    """La segunda versión del motor (tests_ronda2._cuenta_simple), con el riesgo de cada señal por su peso."""
    codigo = inspect.getsource(tests_ronda2._cuenta_simple)
    for antes, despues in [("curva[-1] * r.por_operacion", "curva[-1] * r.por_operacion * peso[k]"),
                           ("desde: int = 0)", "desde: int = 0, peso=None)"),
                           ("fila.enciende >= desde}", "fila.enciende >= desde and peso[k] > 0}")]:
        assert antes in codigo, antes
        codigo = codigo.replace(antes, despues)
    nombres = dict(vars(tests_ronda2))
    exec(codigo, nombres)
    return nombres['_cuenta_simple']


MOTOR_LENTO = _motor_lento()


def rendimientos(capital: np.ndarray) -> np.ndarray:
    cierres = np.r_[20_000, np.asarray(capital).reshape(-1, 24)[:, -1]]
    return cierres[1:] / cierres[:-1] - 1


def sharpe(r: np.ndarray) -> float:
    return r.mean() / math.sqrt(((r - r.mean()) ** 2).sum() / (len(r) - 1)) * math.sqrt(365)


def intervalo(con: np.ndarray, sin: np.ndarray) -> tuple[float, float]:
    """Los extremos del 95 %, con la regla para las cuentas quietas. Los dos rendimientos usan los mismos meses."""
    sorteos = sortear_meses(47)

    def sharpes(r: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n, suma, cuadrados, cambios = (np.bincount(MES, x)[sorteos].sum(axis=1) for x in (np.ones(len(r)), r, r * r, r != 0))
        desviacion = np.sqrt((cuadrados - suma ** 2 / n) / (n - 1))
        return np.where(cambios == 0, 0, suma / n / np.where(cambios == 0, 1, desviacion)) * math.sqrt(365), cambios == 0
    (a, quieta_a), (b, quieta_b) = sharpes(con), sharpes(sin)
    diferencia, quietos = a - b, quieta_a | quieta_b
    bajo, alto = np.percentile(diferencia, [2.5, 97.5])
    if quietos.any():
        bajo = min(bajo, 0.0 if quietos.all() else np.percentile(diferencia[~quietos], 2.5))
    return bajo, alto


def quien_presta(c: r3.Caso, otro: r3.Caso, semilla: int, al_azar: bool) -> np.ndarray:
    """La moneda de `otro` que le toca a cada señal."""
    reparto = np.tile(np.arange(30), (74, 1))                   # de octubre de 2019 a noviembre de 2025
    if al_azar:
        reparto = np.random.default_rng([semilla, 557]).permuted(reparto, axis=1)
    presta = []
    for puesto, t in zip(c.senales['puesto'], c.senales['enciende']):
        mes = (c.m.horas[t].year - 2019) * 12 + c.m.horas[t].month - 10
        turno = [otro.puestos[mes][reparto[mes][(puesto + k) % 30]] for k in range(30)]
        presta.append(next(m for m in turno if otro.m.muere[m] > t))
    return np.array(presta)


def comprobar_datos(datos: np.ndarray, otro: r3.Caso, velas: dict, z: np.ndarray | None, moneda: np.ndarray,
                    enciende: np.ndarray) -> None:
    """Rehace desde las velas los siete datos de 25 señales al azar."""
    horas, nombres = otro.m.horas, otro.m.monedas
    monedas = {x.nombre: x.velas for n, v in velas.items() for x in separar_monedas(n, v, FIN) if x.nombre in nombres}
    prendidas = {n: tests_ronda3._encendida(v) for n, v in monedas.items()}
    cerradas = pd.DataFrame({'cierra': horas[np.maximum(otro.venta, 0)], 'resultado': otro.resultado})[otro.venta >= 0]
    cerradas = cerradas.sort_values('cierra', kind='stable')
    for i in np.random.default_rng(1).choice(len(moneda), 25, replace=False):
        nombre, t = nombres[moneda[i]], horas[enciende[i]]
        lista = [nombres[k] for k in otro.puestos[otro.meses[enciende[i]]]]
        rangos = tests_ronda3._rangos(monedas[nombre])
        a_mano = tests_ronda3._datos_a_mano(monedas, prendidas, rangos, lista, cerradas, nombre, t, 30, 90, 20, 5)
        if z is not None:
            a_mano[5] = z[_fila_de_z(nombre), (t - horas[0]).days]
        assert np.allclose(a_mano, datos[i], rtol=1e-8, atol=1e-8, equal_nan=True), (nombre, t, a_mano, datos[i])


def _fila_de_z(nombre: str) -> int:
    base = nombre.split('.')[0]
    return {'BTC': 0, 'ETH': 1}[base] if base in ('BTC', 'ETH') else int(base[1:])


def notas(datos: np.ndarray, c: r3.Caso, freno: float, tope: float, **_) -> tuple[np.ndarray, int]:
    """La nota de 0 a 100 de cada señal desde enero de 2022, y con cuántos ejemplos se aprendió ese mes de enero."""
    enciende, y = c.senales['enciende'].to_numpy(), np.minimum(np.maximum(c.resultado, -2), tope)
    completa, nota, en_enero = ~np.isnan(datos).any(axis=1), np.full(len(y), np.nan), 0
    for mes in pd.date_range('2022-01-01', '2025-11-01', freq='MS'):
        a, b = c.m.horas.searchsorted(mes), c.m.horas.searchsorted(mes + pd.offsets.MonthBegin(1))
        aprende = [i for i in range(len(y)) if completa[i] and 0 <= c.venta[i] < a]
        assert len(aprende) >= 200
        en_enero = en_enero or len(aprende)
        x, ganado = datos[aprende], y[aprende]
        centro = x.sum(axis=0) / len(x)
        ancho = np.sqrt(((x - centro) ** 2).sum(axis=0) / len(x))
        z = np.clip((x - centro) / ancho, -3, 3)
        # La regresión con freno, como mínimos cuadrados con siete filas más
        filas, meta = np.vstack([z, math.sqrt(freno) * np.eye(7)]), np.r_[ganado - ganado.mean(), np.zeros(7)]
        puntos = np.linalg.lstsq(filas, meta, rcond=None)[0]
        for i in np.flatnonzero((enciende >= a) & (enciende < b)):
            if not completa[i]:
                nota[i] = 50
                continue
            suyo = (np.clip((datos[i] - centro) / ancho, -3, 3) * puntos).sum()
            igual = np.isclose(z @ puntos, suyo, rtol=0, atol=1e-13)
            nota[i] = 100 * ((z @ puntos < suyo) & ~igual).mean() + 50 * igual.mean()
    return nota, en_enero


def tercios(valor: np.ndarray, ganado: np.ndarray) -> list[float]:
    t = pd.DataFrame({'valor': valor, 'ganado': ganado}).dropna(subset=['ganado'])
    t['ganado'] = t.groupby('valor')['ganado'].transform('mean')
    return [x.mean() for x in np.array_split(t.sort_values('valor', kind='stable')['ganado'].to_numpy(), 3)]


def rehacer(escenario: str, semilla: int) -> dict:
    fuerza, depende_de, cambia, presta, _ = r3.ESCENARIOS[escenario]
    velas, z = r3.inventar(semilla, fuerza, depende_de, cambia)
    c = r3.preparar(velas, z)
    otro, velas_o, z_o, moneda = c, velas, z, c.senales['moneda'].to_numpy()
    if presta:
        velas_o, z_o = r3.inventar(semilla + 1_000_000, fuerza, depende_de, cambia)
        otro = r3.preparar(velas_o, z_o)
        moneda = quien_presta(c, otro, semilla, presta == 'al azar')
    enciende = c.senales['enciende'].to_numpy()
    desde = c.m.horas.get_loc(pd.Timestamp('2022-01-01'))
    examen = np.flatnonzero(enciende >= desde)
    datos = r3.siete_datos(otro, moneda, enciende, **NORMALES)
    comprobar_datos(datos, otro, velas_o, z_o, moneda, enciende)
    todas, en_enero = notas(datos, c, **NORMALES)
    nota = todas[examen]

    def cuenta(q: np.ndarray, por: float = 1.0) -> dict:
        """Con el motor lento."""
        peso = np.zeros(len(enciende))
        peso[examen] = q / 50
        costos = CostosCartera(0.001 * por, 0.0005 * por, 0.001 * por)
        curva, operaciones = MOTOR_LENTO(c.m, c.senales, costos, RiesgoCartera(), desde, peso)
        capital, r = np.array(curva), rendimientos(curva)
        concedido = sum(p['arriesga'] / capital[p['entra'] - 1 - desde] for p in operaciones.values() if 'entra' in p)
        cae = (capital <= np.maximum.accumulate(np.r_[20_000, capital])[1:] * 0.85 * (1 + 1e-9)).any()
        return {'r': r, 'sharpe': sharpe(r), 'ganancia': capital[-1] - 20_000, 'concedido': concedido, 'parada': bool(cae)}

    def rapido(q: np.ndarray) -> float:
        peso = np.zeros(len(enciende))
        peso[examen] = q / 50
        return sharpe(rendimientos(r3.cuenta(c.m, c.senales, peso, desde=desde)[0]))
    parejo = np.full(len(examen), 50.0)
    sin, con, sin_caros, con_caros = cuenta(parejo), cuenta(nota), cuenta(parejo, 1.5), cuenta(nota, 1.5)
    giros = range(math.ceil(len(nota) * 0.05), int(len(nota) * 0.95) + 1)
    for k in list(giros)[::len(giros) // 3]:
        assert math.isclose(rapido(np.roll(nota, k)), cuenta(np.roll(nota, k))['sharpe'], rel_tol=1e-9)
    mejoran = 0
    for cual, valor in VARIANTES:
        numeros = NORMALES | {cual: valor}
        otra = notas(r3.siete_datos(otro, moneda, enciende, **numeros), c, **numeros)[0][examen]
        mejoran += rapido(otra) - sin['sharpe'] > 1e-9
    bajo, alto = intervalo(con['r'], sin['r'])
    ventaja = pd.Series(con['r'] - sin['r']).groupby(MES).sum().sort_values()
    quedan = ~np.isin(MES, ventaja.index[-3:])
    r = {'sharpe_sin_notas': sin['sharpe'], 'sharpe_con_notas': con['sharpe'],
         'limite_inferior': bajo, 'limite_superior': alto,
         'giros_superados': np.mean([con['sharpe'] - rapido(np.roll(nota, k)) > 1e-9 for k in giros]),
         'mejora_con_costos': con_caros['sharpe'] - sin_caros['sharpe'], 'variantes_que_mejoran': mejoran,
         'ganancia': con['ganancia'], 'ganancia_con_costos': con_caros['ganancia'], 'parada': con['parada'],
         'parada_con_costos': con_caros['parada'], 'riesgo_pedido': nota.mean() / 50,
         'riesgo_concedido': con['concedido'] / sin['concedido'],
         'mejora_sin_tres_meses': sharpe(con['r'][quedan]) - sharpe(sin['r'][quedan]),
         'cerradas_en_2022': int(((c.venta >= 0) & (c.venta < desde)).sum()), 'ejemplos_en_2022': en_enero,
         'senales': len(nota)}
    r |= zip(('tercio_bajo', 'tercio_medio', 'tercio_alto'), tercios(nota, np.clip(c.resultado[examen], -2, 5)))
    if z is not None:
        propia = c.senales['moneda'].to_numpy()[examen]
        suya = [z[_fila_de_z(c.m.monedas[k]), h // 24] for k, h in zip(propia, enciende[examen])]
        r |= zip(('dato_bajo', 'dato_medio', 'dato_alto'), tercios(suya, c.resultado[examen]))
    demostrada = bajo > 1e-9 and r['giros_superados'] >= 0.975 and r['mejora_con_costos'] > 1e-9 and mejoran == 10
    ayuda = con['sharpe'] - sin['sharpe'] > 1e-9
    return r | {'decision': 'no mejora' if not ayuda else 'mejora demostrada' if demostrada else 'mejora sin demostrar'}


def distinta(mia: float | str, suya: float | str) -> bool:
    if isinstance(suya, float):
        return not math.isclose(mia, suya, rel_tol=1e-6, abs_tol=1e-7)
    return mia != suya


def main() -> int:
    fallan = 0
    for pedido in sys.argv[1:] or ['otro mercado:80012']:
        escenario, semilla = pedido.rsplit(':', 1)
        mio, suyo = rehacer(escenario, int(semilla)), r3.ensayar(escenario, int(semilla))
        distintas = {k: (x, suyo[k]) for k, x in mio.items() if distinta(x, suyo[k])}
        fallan += bool(distintas)
        resumen = f"DISTINTAS: {distintas}" if distintas else f"Iguales las {len(mio)} cifras"
        print(f"{escenario} {semilla}: {mio['decision']}. {resumen}", flush=True)
    return 1 if fallan else 0


if __name__ == '__main__':
    sys.exit(main())
