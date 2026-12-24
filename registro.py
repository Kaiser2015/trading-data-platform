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

import hashlib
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

# Archivos cuyo cambio puede alterar un resultado
CODIGO_QUE_IMPORTA = ['analytics.py', 'costos.py', 'estrategia.py', 'riesgo.py', 'modelos.py']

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


def _json(objeto: dict) -> str:
    return json.dumps(objeto, ensure_ascii=False, sort_keys=True)


def version_codigo() -> str:
    """Huella del código que calcula los resultados. Cambia si cambia una sola letra.

    Los saltos de línea se igualan porque Git los cambia entre Windows y Linux.
    """
    h = hashlib.sha256()
    for nombre in CODIGO_QUE_IMPORTA:
        h.update(Path(__file__).with_name(nombre).read_bytes().replace(b'\r\n', b'\n'))
    return h.hexdigest()[:12]


def _huella(df: pd.DataFrame, columnas: list[str]) -> str:
    """Resume en 12 letras la fecha, el activo y las columnas pedidas de cada vela.

    Se redondea a 8 decimales para que dos computadores den la misma huella.
    """
    orden = df.assign(_t=df.index.to_numpy('datetime64[ns]').astype('int64')).sort_values(['ticker', '_t'])
    h = hashlib.sha256('|'.join(orden['ticker'].astype(str)).encode('utf-8'))
    h.update(orden['_t'].to_numpy('int64').tobytes())
    for col in columnas:
        h.update(col.encode('utf-8') + (np.round(orden[col].to_numpy('float64'), 8) + 0.0).tobytes())
    return h.hexdigest()[:12]


def huella_datos(df: pd.DataFrame, simulado: pd.DataFrame) -> dict:
    """Describe los datos de un experimento.

    Args:
        df: velas antes de generar la señal.
        simulado: lo que recibe el motor, con su señal.

    Returns:
        dict con activos, fechas, número de velas y dos huellas:
          - 'huella': las velas originales.
          - 'entrada': TODO lo que usa el motor (precios, actividad, ATR y
            señal). Si cambia la función que genera la señal, cambia esta
            huella aunque el nombre y los parámetros sean los mismos.
    """
    velas = [c for c in ['open', 'high', 'low', 'close', 'volume', 'n_trades', 'delta'] if c in df]
    return {'activos': sorted(map(str, df['ticker'].unique())), 'desde': str(df.index.min()),
            'hasta': str(df.index.max()), 'velas': len(df), 'huella': _huella(df, velas),
            'entrada': _huella(simulado, ['open', 'low', 'close', 'n_trades', 'ATR14', 'senal'])}


def _metricas_a_dict(metricas: pd.DataFrame) -> dict:
    def limpio(x):
        x = x.item() if hasattr(x, 'item') else x
        return None if isinstance(x, float) and not math.isfinite(x) else x
    return {str(t): {k: limpio(x) for k, x in fila.items()} for t, fila in metricas.iterrows()}


def correr_experimento(df: pd.DataFrame, estrategia: str, hipotesis: str, parametros: dict,
                       generar: Callable[..., pd.DataFrame], costos: Costos = Costos(),
                       riesgo: Riesgo = Riesgo(), capital_inicial: float = CAPITAL_INICIAL,
                       ruta: Path = RUTA_REGISTRO) -> tuple[Resultado, int]:
    """Corre un backtest y lo guarda. Es la única puerta para probar estrategias.

    Args:
        df: velas con sus indicadores, en formato long.
        estrategia: nombre corto, siempre el mismo para la misma idea.
        hipotesis: qué se espera y por qué, escrito ANTES de ver el resultado.
        parametros: los números de esta variante; se pasan a `generar`.
        generar: función (df, **parametros) -> df con la columna senal en 0 y 1.
        ruta: archivo del registro. Se cambia solo en los tests.

    Returns:
        (resultado, número del experimento en el registro).

    Raises:
        ValueError: si falta el nombre o la hipótesis.
        RuntimeError: si el registro ya tiene este mismo experimento con otro
            resultado. No debería pasar nunca; si pasa, algo influye en el
            resultado y no se está guardando.
    """
    if not estrategia.strip() or not hipotesis.strip():
        raise ValueError("Todo experimento necesita nombre e hipótesis")

    simulado = generar(df, **parametros)
    resultado = backtest_realista(simulado, capital_inicial, costos, riesgo)
    metricas = _metricas_a_dict(resultado.metricas)

    identidad = {'estrategia': estrategia, 'parametros': parametros, 'datos': huella_datos(df, simulado),
                 'capital': capital_inicial, 'costos': asdict(costos), 'riesgo': asdict(riesgo),
                 'version_codigo': version_codigo()}
    clave = hashlib.sha256(_json(identidad).encode('utf-8')).hexdigest()
    with closing(sqlite3.connect(ruta)) as con, con:
        con.execute(_TABLA)
        con.execute(
            'INSERT OR IGNORE INTO experimentos (clave, fecha, estrategia, hipotesis, parametros, datos, '
            'capital, costos, riesgo, version_codigo, metricas) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            (clave, datetime.now().isoformat(timespec='seconds'), estrategia, hipotesis, _json(parametros),
             _json(identidad['datos']), capital_inicial, _json(asdict(costos)), _json(asdict(riesgo)),
             identidad['version_codigo'], _json(metricas)))
        numero, guardadas = con.execute('SELECT id, metricas FROM experimentos WHERE clave = ?', (clave,)).fetchone()
    for ticker, m in json.loads(guardadas).items():
        if not math.isclose(m['capital_final'], metricas[ticker]['capital_final'], rel_tol=1e-9):
            raise RuntimeError(f"El experimento #{numero} ya existe con otro resultado en {ticker}")
    return resultado, numero


def leer_registro(ruta: Path = RUTA_REGISTRO) -> pd.DataFrame:
    """Todo el registro, una fila por experimento, del más viejo al más nuevo."""
    if not Path(ruta).exists():
        return pd.DataFrame()
    with closing(sqlite3.connect(ruta)) as con:
        return pd.read_sql_query('SELECT * FROM experimentos ORDER BY id', con)


def contar_intentos(ruta: Path = RUTA_REGISTRO) -> int:
    """Cuántas variantes distintas se han probado. La etapa 3 corrige el Sharpe con este número.

    Cuenta como variante nueva cambiar la estrategia, sus parámetros, los
    límites de riesgo o el código que genera la señal: con todo eso se puede
    elegir "la que mejor salió".

    No cuenta cambiar los costos ni el período de datos: son pruebas de
    resistencia de una misma variante.
    """
    reg = leer_registro(ruta)
    if reg.empty:
        return 0
    datos = reg['datos'].map(json.loads)
    reg = reg.assign(velas=datos.map(lambda d: d['huella']), entrada=datos.map(lambda d: d.get('entrada', '')))
    # Con las MISMAS velas, dos entradas distintas delatan que cambió la señal
    por_velas = reg.groupby(['estrategia', 'parametros', 'riesgo', 'velas'])['entrada'].nunique()
    return int(por_velas.groupby(['estrategia', 'parametros', 'riesgo']).max().sum())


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
