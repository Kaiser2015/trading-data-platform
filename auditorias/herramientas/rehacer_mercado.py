"""
rehacer_mercado.py — Rehace la primera etapa de la ronda 3 siguiendo solo docs/HIPOTESIS_RONDA3.md.

Todo lo que decide se calcula aquí otra vez, con otro código, y se compara con lo que
da el programa definitivo: la moneda que presta los datos, las notas, las cuentas, el
Sharpe, el intervalo, los giros, las variantes, la comparación con BTC y ETH y lo que se
informa.

Lo que no se reescribe: el inventor de mercados, las listas y las señales, que son de
la ronda 2, y el sorteo de los meses. Los siete datos salen del programa con que se
ensayaron las reglas, y 25 señales al azar se comprueban desde las velas. Las segundas
versiones de los datos, del modelo y de la cuenta están en tests_ronda3.py y
tests_ronda2.py. Los giros, los repartos y las variantes usan el motor rápido,
comprobado antes contra el lento.

Uso, desde la carpeta del proyecto (con numba, cerca de un minuto por mercado):
    python auditorias/herramientas/rehacer_mercado.py "otro mercado:80012" mucho:80003
    python auditorias/herramientas/rehacer_mercado.py --corrida datos resultados

La segunda forma rehace la corrida con los datos descargados. Solo funciona si su
resultado ya está guardado en resultados/: antes, nadie puede calcular nada de eso.
"""
from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import ensayo_ronda3  # noqa: E402
import exploracion_ronda3 as r3  # noqa: E402
import tests_ronda3 as segunda  # noqa: E402
from cartera import CostosCartera, RiesgoCartera, simular  # noqa: E402
from monedas import Moneda, leer_monedas, separar_monedas  # noqa: E402
from validacion_ronda2 import FIN, sortear_meses  # noqa: E402

DIAS = pd.date_range('2022-01-01', '2025-11-30')
MES = ((DIAS.year - 2022) * 12 + DIAS.month - 1).to_numpy()
NORMALES = {'corta': 30, 'larga': 90, 'racha': 20, 'freno': 300, 'tope': 5}
VARIANTES = [('corta', 24), ('corta', 36), ('larga', 72), ('larga', 108), ('racha', 16), ('racha', 24), ('freno', 240),
             ('freno', 360), ('tope', 4), ('tope', 6)]
TREINTA, DOS, DOS_CON_NOTAS = (RiesgoCartera(por_operacion=x, total=0.01) for x in (0.01 / 30, 0.005, 0.0025))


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


def _fila_de_z(nombre: str) -> int:
    base = nombre.split('.')[0]
    return {'BTC': 0, 'ETH': 1}[base] if base in ('BTC', 'ETH') else int(base[1:])


def comprobar_datos(datos: np.ndarray, otro: r3.Caso, monedas: dict[str, pd.DataFrame], z: np.ndarray | None,
                    moneda: np.ndarray, enciende: np.ndarray) -> None:
    """Rehace los siete datos de 25 señales al azar desde las velas de cada moneda."""
    horas, nombres = otro.m.horas, otro.m.monedas
    prendidas = {n: segunda._encendida(monedas[n]) for n in nombres}
    cerradas = pd.DataFrame({'cierra': horas[np.maximum(otro.venta, 0)], 'resultado': otro.resultado})[otro.venta >= 0]
    cerradas = cerradas.sort_values('cierra', kind='stable')
    for i in np.random.default_rng(1).choice(len(moneda), 25, replace=False):
        nombre, t = nombres[moneda[i]], horas[enciende[i]]
        lista = [nombres[k] for k in otro.puestos[otro.meses[enciende[i]]]]
        rangos = segunda._rangos(monedas[nombre])
        a_mano = segunda._datos_a_mano(monedas, prendidas, rangos, lista, cerradas, nombre, t, 30, 90, 20, 5)
        if z is not None:
            a_mano[5] = z[_fila_de_z(nombre), (t - horas[0]).days]
        assert np.allclose(a_mano, datos[i], rtol=1e-8, atol=1e-8, equal_nan=True), (nombre, t)


def rehacer(c: r3.Caso, medir: Callable[[dict], np.ndarray]) -> dict:
    """Todo lo que entrega validacion_ronda3.validar, por otro camino.

    Args:
        medir: los siete datos de cada señal, con los números que se le pidan.

    Returns:
        Lo mismo que el informe, y aparte 'nota', la de cada señal, y 'diarios', los rendimientos de las 16 cuentas.
    """
    m, enciende = c.m, c.senales['enciende'].to_numpy()
    desde = m.horas.get_loc(pd.Timestamp('2022-01-01'))
    examen = np.flatnonzero(enciende >= desde)
    # Cómo le fue a cada señal sola, y las notas
    solas = [segunda._sola_a_mano(m, *x) for x in c.senales[['moneda', 'enciende', 'apaga']].itertuples(index=False)]
    ops, datos = pd.DataFrame(solas, columns=['compra', 'venta', 'resultado']).assign(enciende=enciende), medir(NORMALES)
    todas, meses = segunda.notas_a_mano(datos, ops, m.horas, **NORMALES)
    nota, s = todas[examen], c.senales.iloc[examen].reset_index(drop=True)
    lento, normales, caros = segunda._por_otro_camino, CostosCartera(), CostosCartera(0.0015, 0.00075, 0.0015)

    def con_peso(q: np.ndarray) -> pd.DataFrame:
        return s.assign(peso=q / 50)

    def rapido(q: np.ndarray) -> np.ndarray:
        return rendimientos(simular(m, con_peso(q), riesgo=TREINTA, desde=desde)[0])
    grandes = [m.monedas.index('BTC'), m.monedas.index('ETH')]
    dos = m.senales[(480, 240)]
    dos = dos[dos['moneda'].isin(grandes) & (dos['enciende'] >= desde)].assign(segunda=lambda x: x['moneda'] != grandes[0])
    dos = dos.sort_values(['enciende', 'segunda'], ignore_index=True)
    sus_notas = {(k, t): q for k, t, q in zip(s['moneda'], s['enciende'], nota)}
    sus_pesos = np.array([sus_notas[x] for x in zip(dos['moneda'], dos['enciende'])]) / 50
    cuentas = {'sin notas': lento(m, s, normales, TREINTA, desde), 'con notas': lento(m, con_peso(nota), normales, TREINTA, desde),
               'BTC y ETH, sin notas': lento(m, dos, normales, DOS, desde),
               'BTC y ETH, con notas': lento(m, dos.assign(peso=sus_pesos), normales, DOS_CON_NOTAS, desde)}
    sin, con = cuentas['sin notas'], cuentas['con notas']
    sin_caros, con_caros = lento(m, s, caros, TREINTA, desde), lento(m, con_peso(nota), caros, TREINTA, desde)

    def lugares(cuantas: int) -> list[int]:
        return [k for k in range(cuantas + 1) if 20 * k >= cuantas and 20 * k <= 19 * cuantas]
    giros = lugares(len(nota))
    for k in giros[::len(giros) // 3]:
        x = np.roll(nota, k)
        assert np.allclose(rapido(x), lento(m, con_peso(x), normales, TREINTA, desde)['diarios'], rtol=0, atol=1e-10)
    variantes = {}
    for cual, valor in VARIANTES:
        numeros = NORMALES | {cual: valor}
        otra, _ = segunda.notas_a_mano(medir(numeros), ops, m.horas, **numeros)
        variantes[f'{cual} {valor}'] = rapido(otra[examen])
    mejoras = {nombre: sharpe(x) - sin['sharpe'] for nombre, x in variantes.items()}

    # Lo que se informa
    bajo, alto = intervalo(con['diarios'], sin['diarios'])
    ventaja = pd.Series(con['diarios'] - sin['diarios']).groupby(MES).sum().sort_values()
    quedan = ~np.isin(MES, ventaja.index[-3:])
    ganado = np.clip(ops['resultado'].to_numpy()[examen], -2, 5)
    cerradas = ~np.isnan(ganado)
    juntas = [np.corrcoef(np.roll(nota[cerradas], k), ganado[cerradas])[0, 1] for k in (0, *lugares(cerradas.sum()))]
    g = np.random.default_rng(0)
    repartos = [nota[np.lexsort((g.random(len(nota)), s['enciende']))] for _ in range(200)]
    cifras = {
        'sharpe_sin_notas': sin['sharpe'], 'sharpe_con_notas': con['sharpe'], 'limite_inferior': bajo, 'limite_superior': alto,
        'giros_superados': np.mean([con['sharpe'] - sharpe(rapido(np.roll(nota, k))) > 1e-9 for k in giros]),
        'mejora_con_costos': con_caros['sharpe'] - sin_caros['sharpe'], 'mejoras': mejoras,
        'ganancia': con['ganancia'], 'ganancia_con_costos': con_caros['ganancia'], 'parada': con['parada'],
        'parada_con_costos': con_caros['parada'], 'sharpe_btc_eth': cuentas['BTC y ETH, sin notas']['sharpe'],
        'riesgo_pedido': nota.mean() / 50, 'riesgo_concedido': con['riesgo']['concedido_pct'] / sin['riesgo']['concedido_pct'],
        'mejora_sin_tres_meses': sharpe(con['diarios'][quedan]) - sharpe(sin['diarios'][quedan]),
        'tercios': segunda.tercios_a_mano(nota, ganado), 'aciertos_superados': np.mean(np.array(juntas[1:]) < juntas[0]),
        'tercios_de_lo_aprendido': np.mean([x['memoria'] for x in meses], axis=0).tolist(),
        'repartos_superados': np.mean([con['sharpe'] - sharpe(rapido(x)) > 1e-9 for x in repartos]), 'senales': len(nota),
        'sin_algun_dato': int(np.isnan(datos[examen]).any(axis=1).sum()), 'cerradas_en_2022': meses[0]['cerradas'],
        'ejemplos_en_2022': meses[0]['ejemplos']}
    demostrada = (bajo > 1e-9 and cifras['giros_superados'] >= 0.975 and cifras['mejora_con_costos'] > 1e-9
                  and min(mejoras.values()) > 1e-9)
    ayuda = con['sharpe'] - sin['sharpe'] > 1e-9
    entra = (ayuda and demostrada and min(con['ganancia'], con_caros['ganancia']) > 2e-5 and not con['parada'] + con_caros['parada']
             and con['sharpe'] - cifras['sharpe_btc_eth'] > 1e-9)
    return {'decision': 'no mejora' if not ayuda else 'mejora demostrada' if demostrada else 'mejora sin demostrar',
            'sigue_a_las_ocho_pruebas': bool(entra), 'giros': len(giros), 'cifras': cifras, 'cuentas': cuentas, 'nota': todas,
            'diarios': {**{n: x['diarios'] for n, x in cuentas.items()}, 'sin notas, costos por 1,5': sin_caros['diarios'],
                        'con notas, costos por 1,5': con_caros['diarios'], **variantes}}


def de_un_mercado(escenario: str, semilla: int) -> dict:
    """Un mercado inventado de los que usa ensayo_ronda3.py."""
    fuerza, depende_de, cambia, presta, _ = r3.ESCENARIOS[escenario]
    velas, z = r3.inventar(semilla, fuerza, depende_de, cambia)
    c = r3.preparar(velas, z)
    otro, moneda = c, c.senales['moneda'].to_numpy()
    if presta:
        velas, z = r3.inventar(semilla + 1_000_000, fuerza, depende_de, cambia)
        otro = r3.preparar(velas, z)
        moneda = quien_presta(c, otro, semilla, presta == 'al azar')
    enciende = c.senales['enciende'].to_numpy()

    def medir(numeros: dict) -> np.ndarray:
        return r3.siete_datos(otro, moneda, enciende, **numeros)
    monedas = {x.nombre: x.velas for n, v in velas.items() for x in separar_monedas(n, v, FIN)}
    comprobar_datos(medir(NORMALES), otro, monedas, z, moneda, enciende)
    return rehacer(c, medir)


def de_la_descarga(datos: Path) -> tuple[r3.Caso, dict]:
    """La corrida con los datos descargados."""
    listas = pd.read_csv(datos / 'ronda2' / 'listas.csv', parse_dates=['mes']).query('puesto <= 30')
    usadas = {*listas['moneda'], 'BTC', 'ETH'}
    monedas = [Moneda(x.nombre, x.velas.astype({'volumen_usdt': 'float64'}), x.muere) for x in leer_monedas(datos / 'ronda2')
               if x.nombre in usadas]
    c = r3.armar(monedas, listas)
    moneda, enciende = c.senales['moneda'].to_numpy(), c.senales['enciende'].to_numpy()

    def medir(numeros: dict) -> np.ndarray:
        return r3.siete_datos(c, moneda, enciende, **numeros)
    comprobar_datos(medir(NORMALES), c, {x.nombre: x.velas for x in monedas}, None, moneda, enciende)
    return c, rehacer(c, medir)


def distintas(mia: object, suya: object, nombre: str = '') -> list[str]:
    """Las cifras que no coinciden. Solo mira las que tiene la del programa."""
    if isinstance(suya, dict):
        return [x for k in suya for x in distintas(mia[k], suya[k], f'{nombre} {k}')]
    if isinstance(suya, list):
        return [x for k, (a, b) in enumerate(zip(mia, suya, strict=True)) for x in distintas(a, b, f'{nombre} {k}')]
    iguales = math.isclose(mia, suya, rel_tol=1e-6, abs_tol=1e-7) if isinstance(suya, float) else mia == suya
    return [] if iguales else [f'{nombre.strip()}: {mia} contra {suya}']


COMPARADAS = ('decision', 'sigue_a_las_ocho_pruebas', 'giros', 'cifras', 'cuentas')


def revisar_corrida(datos: Path, resultados: Path) -> int:
    """Rehace la corrida guardada en `resultados` y la compara, también señal por señal y día por día."""
    if not (resultados / 'ronda3.json').exists():
        print(f"No hay ninguna corrida guardada en {resultados}. Antes de esa corrida nadie calcula nada con los datos")
        return 1
    suyo = json.loads((resultados / 'ronda3.json').read_text(encoding='utf-8'))
    c, mio = de_la_descarga(datos)
    malas = distintas(mio, {k: suyo[k] for k in COMPARADAS})
    senales = pd.read_csv(resultados / 'ronda3_senales.csv', parse_dates=['enciende'], float_precision='round_trip')
    if not (senales['moneda'].tolist() == [c.m.monedas[k] for k in c.senales['moneda']]
            and np.array_equal(senales['enciende'], c.m.horas[c.senales['enciende']])
            and np.allclose(senales['nota'], mio['nota'], rtol=0, atol=1e-9, equal_nan=True)):
        malas.append('las notas o las señales')
    diarios = pd.read_csv(resultados / 'ronda3_diarios.csv', index_col=0, parse_dates=True, float_precision='round_trip')
    if list(diarios) != list(mio['diarios']) or not diarios.index.equals(DIAS.as_unit(diarios.index.unit)):
        malas.append('las cuentas o los días de ronda3_diarios.csv')
    malas += [f'rendimientos de «{n}»' for n in diarios if not np.allclose(diarios[n], mio['diarios'][n], rtol=0, atol=1e-9)]
    bien = f"Todo igual, también {len(senales)} señales, una por una, y {diarios.shape[1]} cuentas, día por día"
    print(f"{mio['decision']}. {'DISTINTAS: ' + '; '.join(malas) if malas else bien}")
    return 1 if malas else 0


def main() -> int:
    if sys.argv[1:2] == ['--corrida']:
        return revisar_corrida(Path(sys.argv[2]), Path(sys.argv[3]))
    fallan = 0
    for pedido in sys.argv[1:] or ['otro mercado:80012']:
        escenario, semilla = pedido.rsplit(':', 1)
        mio, suyo = de_un_mercado(escenario, int(semilla)), ensayo_ronda3.ensayar((escenario, int(semilla)))
        malas = distintas(mio, {k: suyo[k] for k in COMPARADAS})
        fallan += bool(malas)
        print(f"{escenario} {semilla}: {mio['decision']}. {'DISTINTAS: ' + '; '.join(malas) if malas else 'Todo igual'}", flush=True)
    return 1 if fallan else 0


if __name__ == '__main__':
    sys.exit(main())
