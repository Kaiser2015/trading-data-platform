"""
analytics.py — Módulo 3: indicadores multi-activo y contexto multi-timeframe.

Todas las funciones reciben y retornan formato long (índice datetime, columna
'ticker'). Regla de diseño: toda operación que mira otras filas (shift,
rolling, ewm, cumsum) se agrupa por ticker, para no mezclar activos; las
operaciones fila a fila (high - low, abs, max entre columnas) no lo necesitan.
"""
from __future__ import annotations

import pandas as pd

VENTANA_VOL_ZSCORE = 288   # 288 velas de 5 min = 1 día


def agregar_atr(df: pd.DataFrame) -> pd.DataFrame:
    """Agrega ATR14: media móvil simple del True Range en 14 velas, por ticker.

    TR = max(high - low, |high - close_anterior|, |low - close_anterior|).
    En la primera vela de cada ticker no hay close anterior y el TR es
    high - low: los NaN se ignoran en el máximo. No se rellenan con 0, porque
    |high - 0| daría un TR del tamaño del precio.

    Nota: es el ATR con media simple, no el suavizado de Wilder que usa
    TradingView, así que los valores difieren ligeramente.

    Args:
        df: OHLCV en formato long. No se modifica.

    Returns:
        Copia con la columna ATR14.
    """
    df = df.copy()
    close_prev = df.groupby('ticker')['close'].shift(1)
    tr = pd.concat([
        df['high'] - df['low'],
        (df['high'] - close_prev).abs(),
        (df['low'] - close_prev).abs()
    ], axis=1).max(axis=1)
    df['ATR14'] = tr.groupby(df['ticker']).transform(lambda s: s.rolling(14).mean())
    return df


def agregar_vwap(df: pd.DataFrame) -> pd.DataFrame:
    """Agrega vwap_dia: VWAP anclado al inicio de cada día, por ticker.

    VWAP = suma(precio típico * volumen) / suma(volumen), acumulado desde la
    primera vela del día y reiniciado en cada cambio de día.
    Precio típico = (high + low + close) / 3.

    Si un día empieza con velas de volumen 0, el VWAP de esas velas es NaN
    (0/0) hasta el primer trade del día.

    Args:
        df: OHLCV en formato long. No se modifica.

    Returns:
        Copia con la columna vwap_dia.
    """
    df = df.copy()
    precio_tipico = (df['high'] + df['low'] + df['close']) / 3
    df['_num'] = precio_tipico * df['volume']

    agrupador = df.groupby(['ticker', pd.Grouper(freq='D')])
    df['vwap_dia'] = agrupador['_num'].cumsum() / agrupador['volume'].cumsum()
    return df.drop(columns='_num')


def agregar_indicadores(df_long: pd.DataFrame) -> pd.DataFrame:
    """Agrega los indicadores de la plataforma, calculados dentro de cada ticker.

    Columnas nuevas:
        retorno: variación porcentual del close respecto a la vela anterior.
        SMA20: media móvil simple de 20 velas del close.
        EMA20: media exponencial de 20 velas (adjust=False, como TradingView).
        ATR14: ver agregar_atr.
        vwap_dia: ver agregar_vwap.
        vol_zscore: z-score del volumen contra la media y desviación de las
            últimas 288 velas. Se usa ventana móvil y no la historia completa
            para no usar información futura (ver
            tests.test_indicadores_sin_lookahead).

    Args:
        df_long: OHLCV en formato long, ordenado cronológicamente dentro de
            cada ticker. No se modifica.

    Returns:
        Copia con las columnas nuevas.
    """
    df_long = df_long.copy()
    por_ticker = df_long.groupby('ticker')['close']

    df_long['retorno'] = por_ticker.pct_change()
    df_long['SMA20'] = por_ticker.transform(lambda s: s.rolling(20).mean())
    df_long['EMA20'] = por_ticker.transform(lambda s: s.ewm(span=20, adjust=False).mean())
    df_long = agregar_atr(df_long)
    df_long = agregar_vwap(df_long)

    volumen = df_long.groupby('ticker')['volume']
    media = volumen.transform(lambda s: s.rolling(VENTANA_VOL_ZSCORE, min_periods=20).mean())
    std = volumen.transform(lambda s: s.rolling(VENTANA_VOL_ZSCORE, min_periods=20).std())
    df_long['vol_zscore'] = (df_long['volume'] - media) / std
    return df_long


def contexto_multi_timeframe(df_long: pd.DataFrame, df_superior: pd.DataFrame,
                             columnas: list[str], sufijo: str = '_sup') -> pd.DataFrame:
    """Pega columnas de un timeframe superior a cada vela del inferior, sin lookahead.

    Cada vela inferior recibe los valores de la última vela superior YA
    CERRADA de su mismo ticker. Como el resample etiqueta las velas por su
    inicio (la vela de 1h '10:00' cierra a las 11:00), las columnas superiores
    se desplazan una vela (shift(1)) antes del merge_asof backward. Así, la
    vela de las 10:35 recibe los valores de la vela 09:00-10:00, que ya cerró.

    Args:
        df_long: velas del timeframe inferior, en formato long.
        df_superior: velas del timeframe superior con sus indicadores ya
            calculados, en formato long.
        columnas: columnas de df_superior que se traen.
        sufijo: se agrega al nombre de cada columna traída
            ('SMA20' -> 'SMA20_sup') para no chocar con las del inferior.

    Returns:
        Copia de df_long, ordenada por tiempo, con las columnas nuevas.
    """
    columnas = list(columnas)
    izq = df_long.sort_index().reset_index()
    sup = df_superior[['ticker'] + columnas].sort_index().copy()

    # Anti-lookahead: cada etiqueta lleva los valores de la vela anterior (cerrada)
    sup[columnas] = sup.groupby('ticker')[columnas].shift(1)
    sup = sup.reset_index().rename(columns={c: c + sufijo for c in columnas})

    # merge_asof exige la clave temporal ordenada
    izq = izq.sort_values('timestamp')
    sup = sup.sort_values('timestamp')

    out = pd.merge_asof(izq, sup, on='timestamp', by='ticker', direction='backward')
    return out.set_index('timestamp')