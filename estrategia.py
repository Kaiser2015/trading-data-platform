"""
estrategia.py — Módulo 4: señales y backtest vectorizado multi-activo.

La estrategia de ejemplo combina precio vs VWAP diario con la pendiente de la
SMA20. El backtest aplica la señal sin lookahead y calcula métricas por ticker.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def generar_senales(df_long: pd.DataFrame) -> pd.DataFrame:
    """Agrega la columna senal (1 long, -1 short, 0 fuera) por confluencia.

    Long:  close > vwap_dia y SMA20 subiendo (mayor que en la vela anterior).
    Short: close < vwap_dia y SMA20 bajando.
    Fuera: cualquier otro caso, incluidas las velas donde la SMA20 aún no existe.

    La señal de la vela t usa solo datos hasta el close de t.

    Args:
        df_long: salida de agregar_indicadores (requiere close, vwap_dia y
            SMA20). No se modifica.

    Returns:
        Copia ordenada por tiempo con la columna senal.
    """
    df_long = df_long.copy().sort_index()
    pendiente = df_long.groupby('ticker')['SMA20'].shift(1)   # SMA20 de la vela anterior

    condiciones = [
        (df_long['close'] > df_long['vwap_dia']) & (df_long['SMA20'] > pendiente),
        (df_long['close'] < df_long['vwap_dia']) & (df_long['SMA20'] < pendiente)
    ]
    df_long['senal'] = np.select(condiciones, [1, -1], default=0)
    return df_long


def backtest(df_long: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Backtest vectorizado por ticker, sin lookahead.

    Modelo de ejecución: cuando la señal cambia al close de la vela t, la
    orden se ejecuta a ese close y la posición gana o pierde desde la vela
    t + 1. Por eso senal_ejecutable = senal.shift(1) dentro de cada ticker.
    Es una idealización sin comisiones ni slippage; los costos llegan en el Mes 4.

    Columnas nuevas: retorno, senal_ejecutable, retorno_estrategia,
    equity (capital reinvertido, cumprod) y equity_bh (buy & hold).

    Args:
        df_long: salida de generar_senales. No se modifica.

    Returns:
        (df, metricas). metricas tiene una fila por ticker con:
          - retorno_total_pct, retorno_buyhold_pct
          - max_drawdown_pct, max_drawdown_bh_pct (negativos)
          - dias_long, dias_short, dias_fuera: cuentan VELAS (el nombre viene
            del Día 5, con datos diarios); el NaN inicial de la posición
            cuenta como fuera
          - num_cambios_senal: transiciones de posición, contadas por ticker
          - win_rate_dias_pct: % de velas con ganancia, sobre las velas en mercado
        Todas las métricas _pct están en escala 0-100.
    """
    df = df_long.copy().sort_index()
    g = df['ticker']

    df['retorno'] = df.groupby('ticker')['close'].pct_change()
    df['senal_ejecutable'] = df.groupby('ticker')['senal'].shift(1)   # anti-lookahead
    df['retorno_estrategia'] = df['senal_ejecutable'] * df['retorno']
    df['equity'] = (1 + df['retorno_estrategia']).groupby(g).cumprod().fillna(1.0)
    df['equity_bh'] = (1 + df['retorno']).groupby(g).cumprod().fillna(1.0)

    def _max_dd_pct(columna: str) -> pd.Series:
        pico = df.groupby('ticker')[columna].cummax()
        return (df[columna] / pico - 1).groupby(g).min() * 100

    s = df['senal_ejecutable']
    en_mercado = ((s == 1) | (s == -1)).groupby(g).sum()

    metricas = pd.DataFrame({
        'retorno_total_pct':   (df.groupby('ticker')['equity'].last() - 1) * 100,
        'retorno_buyhold_pct': (df.groupby('ticker')['equity_bh'].last() - 1) * 100,
        'max_drawdown_pct':    _max_dd_pct('equity'),
        'max_drawdown_bh_pct': _max_dd_pct('equity_bh'),
        'dias_long':           (s == 1).groupby(g).sum(),
        'dias_short':          (s == -1).groupby(g).sum(),
        'dias_fuera':          ((s == 0) | s.isna()).groupby(g).sum(),
        'num_cambios_senal':   (s.groupby(g).diff().abs() > 0).groupby(g).sum(),
        'win_rate_dias_pct':   (df['retorno_estrategia'] > 0).groupby(g).sum() / en_mercado * 100,
    })
    return df, metricas