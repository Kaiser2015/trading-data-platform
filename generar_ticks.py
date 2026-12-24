"""Crea un DataFrame con datos sinteticos sobre tres activos"""


import numpy as np
import pandas as pd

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
    ticks = pd.concat(frames).sort_values('timestamp').reset_index(drop=True)
    return ticks