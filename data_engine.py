"""
data_engine.py — Módulo 1: ingesta y almacenamiento de datos.
 
Genera tick data sintético, lo convierte a velas OHLCV con delta, optimiza
dtypes y guarda/carga en Parquet. Incluye el benchmark del checkpoint del
Mes 1 (1M de ticks -> OHLCV en menos de 5 s).
"""
from __future__ import annotations
 
import time
from pathlib import Path
 
import numpy as np
import pandas as pd
from pandas.api import types as ptypes
 
 
def generar_ticks(n_ticks: int = 1_000_000, seed: int = 42) -> pd.DataFrame:
    """Simula tick data sintético de 3 activos (BTC, ETH, SOL).
 
    Precios: random walk sin tendencia, así que ninguna estrategia tiene
    ventaja real sobre estos datos. Timestamps irregulares, como en ticks
    reales (pasos exponenciales con media de 250 ms). is_buyer es 50/50.
 
    Args:
        n_ticks: total aproximado de ticks. Se reparte entre los 3 activos
            con división entera, así que el total real es 3 * (n_ticks // 3)
            (1_000_000 -> 999_999).
        seed: semilla aleatoria. La misma semilla genera exactamente los
            mismos datos (los tests dependen de esto).
 
    Returns:
        DataFrame con RangeIndex y columnas timestamp, ticker, price, qty,
        is_buyer, ordenado cronológicamente (los tickers quedan intercalados).
    """
    np.random.seed(seed)
 
    specs = {                      # precio_inicial, vol_por_tick, lambda_qty
        'BTC': (42000, 8.0,  0.05),
        'ETH': (2300,  0.9,  0.8),
        'SOL': (95,    0.05, 15.0),
    }
    frames = []
    for ticker, (p0, vol, lam) in specs.items():
        n = n_ticks // 3
        # timestamps irregulares (como ticks reales): pasos exponenciales en ms
        pasos_ms = np.random.exponential(250, n).astype('int64') + 1
        ts = pd.Timestamp('2024-03-01') + pd.to_timedelta(pasos_ms.cumsum(), unit='ms')
        precio = p0 + np.cumsum(np.random.randn(n) * vol)
        frames.append(pd.DataFrame({
            'timestamp': ts,
            'ticker':    ticker,
            'price':     precio,
            'qty':       np.random.exponential(lam, n),
            'is_buyer':  np.random.choice([True, False], n)
        }))
    return pd.concat(frames).sort_values('timestamp').reset_index(drop=True)
 
 
def ticks_a_ohlcv(ticks: pd.DataFrame, timeframe: str = '5min') -> pd.DataFrame:
    """Convierte tick data a velas OHLCV con delta, en formato long.
 
    Política de velas vacías (sin ticks dentro del rango del activo): precio
    plano en el último close del ticker (ffill por ticker) y volume = delta = 0.
    Las filas se conservan para mantener la grilla temporal regular: borrarlas
    alteraría rolling windows, shifts y conteos de velas (ver Día 5).
 
    Args:
        ticks: columnas timestamp, ticker, price, qty, is_buyer. No se modifica.
        timeframe: alias de frecuencia de pandas ('5min', '1h', ...).
 
    Returns:
        DataFrame long con índice datetime (inicio de cada vela) y columnas
        ticker, open, high, low, close, volume, n_trades, delta. El delta es
        la qty compradora menos la vendedora de cada vela
        (is_buyer=True -> el agresor fue el comprador).
    """
    df = ticks.set_index('timestamp')
    df = df.assign(qty_signed=np.where(df['is_buyer'], df['qty'], -df['qty']))
 
    reglas = {
        'price':      ['first', 'max', 'min', 'last'],
        'qty':        ['sum', 'count'],
        'qty_signed': 'sum'
    }
    out = df.groupby('ticker').resample(timeframe).agg(reglas)
    out.columns = ['open', 'high', 'low', 'close', 'volume', 'n_trades', 'delta']
    out = out.reset_index(level='ticker')
 
    # Política de velas vacías: precio plano (último close del ticker), sin actividad
    vacias = out['n_trades'] == 0
    out['close'] = out.groupby('ticker')['close'].ffill()
    for col in ['open', 'high', 'low']:
        out.loc[vacias, col] = out.loc[vacias, 'close']
    out['volume'] = out['volume'].fillna(0)
    out['delta'] = out['delta'].fillna(0)
    return out
 
 
def optimizar_dtypes(df: pd.DataFrame, precios: list[str] | None = None) -> pd.DataFrame:
    """Reduce la memoria eligiendo el dtype mínimo para cada columna.
 
    Reglas, columna por columna:
      - texto con ratio de unicidad < 0.5 -> category
      - enteros con exactamente 2 valores -> bool
      - resto de enteros -> el entero más pequeño que contenga los datos
      - floats -> float32 cuando el downcast lo permite
 
    Las columnas de `precios` conservan float64: float32 solo tiene ~7 dígitos
    significativos, y un error de redondeo en precios se acumula en el P&L.
 
    Args:
        df: DataFrame a optimizar. No se modifica.
        precios: columnas que deben conservar float64.
 
    Returns:
        Copia optimizada del DataFrame.
    """
    precios = precios or []
    df = df.copy()
    for col in df.columns:
        if col in precios:
            continue
        serie = df[col]
        nuniq = serie.nunique()
        ratio = nuniq / len(df)
        if ptypes.is_string_dtype(serie) and ratio < 0.5:
            df[col] = serie.astype('category')
        elif ptypes.is_integer_dtype(serie):
            if nuniq == 2:
                df[col] = serie.astype(bool)
            else:
                df[col] = pd.to_numeric(serie, downcast='integer')
        elif ptypes.is_float_dtype(serie):
            df[col] = pd.to_numeric(serie, downcast='float')
    return df
 
 
def guardar_parquet(df: pd.DataFrame, ruta: str | Path) -> None:
    """Guarda el DataFrame en Parquet con compresión snappy.
 
    Crea las carpetas intermedias si no existen. A diferencia de CSV, Parquet
    conserva los dtypes (category, int16, DatetimeIndex...).
 
    Args:
        df: DataFrame a guardar.
        ruta: ruta del archivo .parquet.
    """
    ruta_path = Path(ruta)
    ruta_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(ruta_path, compression='snappy')
 
 
def cargar_parquet(ruta: str | Path, columnas: list[str] | None = None) -> pd.DataFrame:
    """Carga un archivo Parquet, completo o solo algunas columnas.
 
    Args:
        ruta: ruta del archivo .parquet.
        columnas: si se indican, solo se leen esas columnas del disco
            (más rápido y con menos memoria que cargar todo).
 
    Returns:
        DataFrame con los dtypes originales.
 
    Raises:
        FileNotFoundError: si el archivo no existe.
    """
    ruta_path = Path(ruta)
    if not ruta_path.exists():
        raise FileNotFoundError(f"No se encontró el archivo en la ruta: {ruta_path.resolve()}")
    return pd.read_parquet(ruta_path, columns=columnas)
 
 
def benchmark_ingestion(n_ticks: int = 1_000_000) -> dict[str, float | int | bool]:
    """Mide la velocidad del pipeline ticks -> OHLCV (checkpoint del Mes 1).
 
    La generación de datos queda fuera del cronómetro: solo se mide
    ticks_a_ohlcv, que es el pipeline propio.
 
    Args:
        n_ticks: ticks a generar (ver generar_ticks para el total real).
 
    Returns:
        dict con n_ticks (ticks realmente procesados), segundos,
        ticks_por_segundo y cumple_meta (True si tardó menos de 5 s).
    """
    ticks = generar_ticks(n_ticks)
 
    t0 = time.perf_counter()
    ticks_a_ohlcv(ticks)
    segundos = time.perf_counter() - t0
 
    return {
        'n_ticks': len(ticks),
        'segundos': segundos,
        'ticks_por_segundo': len(ticks) / segundos,
        'cumple_meta': segundos < 5,
    }
 