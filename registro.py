"""
registro.py — Módulo 10: memoria de todos los experimentos.

Cada backtest queda guardado en registro.db (SQLite), salga bien o mal. Si se
prueban 50 variantes y solo se cuenta la mejor, el resultado engaña: aquí queda
escrito cuántas fueron, y la etapa 3 usa ese número para corregir el Sharpe.

Repetir un experimento idéntico no lo cuenta dos veces.

Uso:
    python registro.py        muestra lo que hay guardado
"""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import math
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from costos import Costos
from estrategia import CAPITAL_INICIAL, Resultado, backtest_realista
from riesgo import Riesgo

RUTA_REGISTRO = Path('registro.db')

# El motor: si cambia, el resultado puede cambiar, pero la estrategia sigue siendo la misma
CODIGO_MOTOR = ['costos.py', 'estrategia.py', 'modelos.py', 'riesgo.py']

# Los indicadores se calculan antes de la señal, así que siempre forman parte de ella
CODIGO_INDICADORES = 'analytics.py'

_TABLA = """
CREATE TABLE IF NOT EXISTS experimentos (
    id             INTEGER PRIMARY KEY,
    clave          TEXT NOT NULL UNIQUE,
    fecha          TEXT NOT NULL,
    estrategia     TEXT NOT NULL,
    hipotesis      TEXT NOT NULL,
    parametros     TEXT NOT NULL,
    datos          TEXT NOT NULL,
    capital        REAL NOT NULL,
    costos         TEXT NOT NULL,
    riesgo         TEXT NOT NULL,
    version_codigo TEXT NOT NULL,
    metricas       TEXT NOT NULL
)"""


def _normalizar(x):
    """Escribe de una sola forma los números iguales: 2, 2.0 y np.int64(2) quedan como 2."""
    if isinstance(x, dict):
        return {str(k): _normalizar(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_normalizar(v) for v in x]
    x = x.item() if isinstance(x, np.generic) else x
    return int(x) if isinstance(x, float) and x.is_integer() else x


def _json(objeto: dict) -> str:
    return json.dumps(objeto, ensure_ascii=False, sort_keys=True)


def _huella_archivos(rutas: list[Path]) -> str:
    """Huella de varios archivos. Cambia si cambia una sola letra.

    Los saltos de línea se igualan porque Git los cambia entre Windows y Linux.
    """
    h = hashlib.sha256()
    for ruta in rutas:
        h.update(ruta.name.encode('utf-8') + ruta.read_bytes().replace(b'\r\n', b'\n'))
    return h.hexdigest()[:12]


def version_motor() -> str:
    """Huella del código que simula las operaciones."""
    return _huella_archivos([Path(__file__).with_name(n) for n in CODIGO_MOTOR])


def version_senal(generar: Callable) -> str:
    """Huella del código que decide cuándo comprar.

    Incluye el nombre de la función, el archivo donde está escrita, los archivos
    del proyecto que ese archivo importa (directa o indirectamente) y
    analytics.py. El nombre hace falta porque dos reglas distintas pueden estar
    en el mismo archivo. El motor queda fuera porque tiene su propia huella.

    Raises:
        ValueError: si `generar` no es una función normal, escrita con nombre en
            un archivo. Una función anónima o creada dentro de otra puede
            esconder números que no quedarían en `parametros`.
    """
    if not inspect.isfunction(generar) or '<' in generar.__qualname__ or generar.__closure__:
        raise ValueError("La función de la señal debe estar escrita con nombre en un archivo, no ser "
                         "anónima ni estar dentro de otra. Sus números van en `parametros`.")
    pendientes = [Path(inspect.getsourcefile(generar)).resolve(), Path(__file__).resolve().with_name(CODIGO_INDICADORES)]
    vistos: list[Path] = []
    while pendientes:
        ruta = pendientes.pop()
        if ruta in vistos or ruta.name in CODIGO_MOTOR:
            continue
        vistos.append(ruta)
        for nodo in ast.walk(ast.parse(ruta.read_bytes())):
            nombres = ([a.name for a in nodo.names] if isinstance(nodo, ast.Import)
                       else [nodo.module] if isinstance(nodo, ast.ImportFrom) and nodo.module else [])
            pendientes += [r for n in nombres if (r := ruta.with_name(n.split('.')[0] + '.py')).exists()]
    return f'{generar.__qualname__}@{_huella_archivos(sorted(vistos, key=lambda r: r.name))}'


def _huella(df: pd.DataFrame, columnas: list[str], decimales: int | None = None) -> str:
    """Resume en 12 letras la fecha, el activo y las columnas pedidas de cada vela.

    Sin `decimales` usa los números exactos: cambia con la diferencia más pequeña.
    """
    orden = df.assign(_t=df.index.to_numpy('datetime64[ns]').astype('int64')).sort_values(['ticker', '_t'])
    h = hashlib.sha256('|'.join(orden['ticker'].astype(str)).encode('utf-8'))
    h.update(orden['_t'].to_numpy('int64').tobytes())
    for col in columnas:
        x = orden[col].to_numpy('float64')
        h.update(col.encode('utf-8') + (x if decimales is None else np.round(x, decimales) + 0.0).tobytes())
    return h.hexdigest()[:12]


def huella_datos(df: pd.DataFrame, simulado: pd.DataFrame, desde: pd.Timestamp | None = None) -> dict:
    """Describe los datos de un experimento.

    Args:
        df: velas antes de generar la señal.
        simulado: lo que recibe el motor, con su señal.
        desde: ver correr_experimento.

    Returns:
        dict con activos, fechas, número de velas y tres huellas:
          - 'huella': las velas originales.
          - 'entrada': TODO lo que usa el motor (precios, actividad, ATR y
            señal), con los números exactos. Identifica el experimento.
          - 'entrada_redondeada': lo mismo a 8 decimales. Sirve para contar
            variantes sin que el redondeo de otro computador parezca una nueva.
    """
    del_motor = ['open', 'low', 'close', 'n_trades', 'ATR14', 'senal']
    velas = [c for c in ['open', 'high', 'low', 'close', 'volume', 'n_trades', 'delta'] if c in df]
    datos = {'activos': sorted(map(str, df['ticker'].unique())), 'desde': str(df.index.min()),
             'hasta': str(df.index.max()), 'velas': len(df), 'huella': _huella(df, velas),
             'entrada': _huella(simulado, del_motor),
             'entrada_redondeada': _huella(simulado, del_motor, decimales=8)}
    return datos if desde is None else {**datos, 'simulado_desde': str(desde)}


def _metricas_a_dict(metricas: pd.DataFrame) -> dict:
    def limpio(x):
        x = x.item() if hasattr(x, 'item') else x
        return None if isinstance(x, float) and not math.isfinite(x) else x
    return {str(t): {k: limpio(x) for k, x in fila.items()} for t, fila in metricas.iterrows()}


def _iguales(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def correr_experimento(df: pd.DataFrame, estrategia: str, hipotesis: str, parametros: dict,
                       generar: Callable[..., pd.DataFrame], costos: Costos = Costos(),
                       riesgo: Riesgo = Riesgo(), capital_inicial: float = CAPITAL_INICIAL,
                       ruta: Path = RUTA_REGISTRO,
                       desde: pd.Timestamp | None = None) -> tuple[Resultado, int]:
    """Corre un backtest y lo guarda. Es la única puerta para probar estrategias.

    Args:
        df: velas con sus indicadores, en formato long.
        estrategia: nombre corto, siempre el mismo para la misma idea.
        hipotesis: qué se espera y por qué, escrito ANTES de ver el resultado.
        parametros: los números de esta variante; se pasan a `generar`.
        generar: función (df, **parametros) -> df con la columna senal en 0 y 1.
            Debe estar escrita con nombre en un archivo (ver version_senal).
        ruta: archivo del registro. Se cambia solo en los tests.
        desde: primera vela que se simula, con cuenta nueva. Las anteriores solo
            dan historia a la señal y a los indicadores: ese día ya se conocían.

    Returns:
        (resultado, número del experimento en el registro).

    Raises:
        ValueError: si falta el nombre o la hipótesis, o si `generar` es anónima.
        RuntimeError: si el registro ya tiene este mismo experimento con otro
            resultado. No debería pasar nunca; si pasa, algo influye en el
            resultado y no se está guardando.
    """
    if not estrategia.strip() or not hipotesis.strip():
        raise ValueError("Todo experimento necesita nombre e hipótesis")

    codigo = f'motor:{version_motor()} señal:{version_senal(generar)}'
    simulado = generar(df, **parametros)
    if desde is not None:
        simulado = simulado[simulado.index >= desde]
    resultado = backtest_realista(simulado, capital_inicial, costos, riesgo)
    metricas = _metricas_a_dict(resultado.metricas)

    parametros, costos_, riesgo_ = (_normalizar(d) for d in (parametros, asdict(costos), asdict(riesgo)))
    identidad = {'estrategia': estrategia, 'parametros': parametros, 'datos': huella_datos(df, simulado, desde),
                 'capital': _normalizar(float(capital_inicial)), 'costos': costos_, 'riesgo': riesgo_,
                 'version_codigo': codigo}
    clave = hashlib.sha256(_json(identidad).encode('utf-8')).hexdigest()
    with closing(sqlite3.connect(ruta)) as con, con:
        con.execute(_TABLA)
        con.execute(
            'INSERT OR IGNORE INTO experimentos (clave, fecha, estrategia, hipotesis, parametros, datos, '
            'capital, costos, riesgo, version_codigo, metricas) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            (clave, datetime.now().isoformat(timespec='seconds'), estrategia, hipotesis, _json(parametros),
             _json(identidad['datos']), capital_inicial, _json(costos_), _json(riesgo_),
             codigo, _json(metricas)))
        numero, guardadas = con.execute('SELECT id, metricas FROM experimentos WHERE clave = ?', (clave,)).fetchone()
    for ticker, m in json.loads(guardadas).items():
        distintas = [k for k in m if not _iguales(m[k], metricas[ticker].get(k))]
        if distintas:
            raise RuntimeError(f"El experimento #{numero} ya existe con otro resultado en {ticker}: {distintas}")
    return resultado, numero


def leer_registro(ruta: Path = RUTA_REGISTRO) -> pd.DataFrame:
    """Todo el registro, una fila por experimento, del más viejo al más nuevo."""
    if not Path(ruta).exists():
        return pd.DataFrame()
    with closing(sqlite3.connect(ruta)) as con:
        return pd.read_sql_query('SELECT * FROM experimentos ORDER BY id', con)


def _resultado(metricas: str) -> str:
    """Lo que ganó, operó y pagó cada activo, en una sola forma comparable."""
    return _json({t: [round(m['capital_final'], 6), m['num_operaciones'], round(m['comision_total'], 6)]
                  for t, m in json.loads(metricas).items()})


def _misma_senal(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    """True si dos versiones del código dieron lo mismo en todas las velas donde se probaron las dos."""
    x, y = (g.groupby('velas')['entrada'].agg(frozenset) for g in (a, b))
    comunes = x.index.intersection(y.index)
    return len(comunes) > 0 and all(x[v] == y[v] for v in comunes)


def contar_intentos(ruta: Path = RUTA_REGISTRO) -> int:
    """Cuántas variantes distintas se han probado. La etapa 3 corrige el Sharpe con este número.

    Cuenta como variante nueva cambiar la estrategia, sus parámetros, los
    límites de riesgo o el código que genera la señal: con todo eso se puede
    elegir "la que mejor salió". Si algo fuera del código cambia la señal sobre
    las mismas velas, también cuenta.

    No cuenta cambiar los costos, el período de datos ni el código del motor:
    son la misma variante bajo otras condiciones. Tampoco cuenta editar el
    código sin cambiar la señal, siempre que las dos versiones se hayan corrido
    sobre las mismas velas: entre dos resultados iguales no se puede elegir.

    Ante la duda cuenta de más: eso hace la corrección del Sharpe más exigente.
    """
    reg = leer_registro(ruta)
    if reg.empty:
        return 0
    datos = reg['datos'].map(json.loads)
    for columna in ['parametros', 'riesgo']:        # las filas viejas guardaban 2.0 donde ahora va 2
        reg[columna] = reg[columna].map(lambda t: _json(_normalizar(json.loads(t))))
    reg = reg.assign(velas=datos.map(lambda d: d['huella'] + d.get('simulado_desde', '')),
                     entrada=datos.map(lambda d: d.get('entrada_redondeada', '')),
                     senal=reg['version_codigo'].map(lambda v: v.partition('señal:')[2]),
                     resultado=reg['metricas'].map(_resultado))

    # Las filas de antes de que existiera la huella de la señal sobran si otra
    # fila de la misma estrategia dio exactamente el mismo resultado
    claves = pd.MultiIndex.from_frame(reg[['estrategia', 'parametros', 'riesgo', 'resultado']])
    vieja = (reg['senal'] == '').to_numpy()
    reg = reg[~(vieja & claves.isin(claves[~vieja]))]

    total = 0
    for _, grupo in reg.groupby(['estrategia', 'parametros', 'riesgo']):
        distintas: list[pd.DataFrame] = []
        for _, version in grupo.groupby('senal'):
            iguales = [_misma_senal(version, d) for d in distintas]
            # Si coincide con varias, las une a todas: son la misma variante
            juntas = pd.concat([version, *(d for d, igual in zip(distintas, iguales) if igual)])
            distintas = [d for d, igual in zip(distintas, iguales) if not igual] + [juntas]
        # Con las MISMAS velas y el mismo código, dos entradas distintas delatan que
        # algo más cambió la señal: cada una de más es otra variante
        total += sum(1 + int((d.groupby('velas')['entrada'].nunique() - 1).sum()) for d in distintas)
    return total


if __name__ == '__main__':
    reg = leer_registro()
    if reg.empty:
        print("El registro está vacío. Corre `python laboratorio.py`.")
    for e in reg.itertuples():
        print(f"\n#{e.id}  {e.fecha}  {e.estrategia}  {e.parametros}")
        print(f"    hipótesis: {e.hipotesis}")
        for ticker, m in json.loads(e.metricas).items():
            print(f"    {ticker}: {m['retorno_total_pct']:+.2f} % | caída máx. {m['max_drawdown_pct']:.2f} % | "
                  f"{m['num_operaciones']} operaciones")
    if not reg.empty:
        print(f"\n{len(reg)} experimentos, {contar_intentos()} variantes distintas")
