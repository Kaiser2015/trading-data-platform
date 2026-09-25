"""
reporte.py — Módulo 5: análisis de portafolio sobre el resultado del backtest.

Consume la salida de estrategia.backtest():
    df_long  : formato long (índice datetime, columna 'ticker') con al menos
               close, high, low, volume, delta, retorno, senal_ejecutable
    metricas : DataFrame (fila por ticker) con las 9 métricas del backtest

Produce tres piezas: tabla resumen, matriz de correlación de retornos y un
veredicto en texto. Imprime (junto con main.py, es el único módulo que lo
hace) y además RETORNA todo en un dict, para que main.py o los tests puedan
usar los resultados sin tener que parsear texto.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Menos de 10 velas por cambio de posición (< 50 min en velas de 5min)
# se considera rotación alta: los costos empiezan a dominar el resultado.
UMBRAL_ROTACION_VELAS = 10


def tabla_resumen(df_long: pd.DataFrame, metricas: pd.DataFrame,
                  fee_pct: float = 0.10) -> pd.DataFrame:
    """Une estadísticas descriptivas por ticker con las métricas del backtest.

    Agrega una estimación de costos: turnover (unidades de posición operadas)
    × fee_pct. Un flip long→short opera 2 unidades. Es una aproximación
    LINEAL, solo para dimensionar el orden de magnitud: el modelado correcto
    de comisiones y slippage llega en el Mes 4.

    Args:
        df_long: salida de backtest() en formato long.
        metricas: métricas por ticker de backtest().
        fee_pct: comisión por unidad operada, en % (0.10 = 0.10%).

    Returns:
        DataFrame con una fila por ticker.
    """
    df = df_long.assign(rango=df_long['high'] - df_long['low'])
    g = df['ticker']

    descriptivo = df.groupby('ticker').agg(         # named aggregation (Día 3)
        velas=('close', 'size'),
        precio_inicial=('close', 'first'),
        precio_final=('close', 'last'),
        volatilidad_pct=('retorno', 'std'),
        rango_promedio=('rango', 'mean'),
        volumen_total=('volume', 'sum'),
        delta_neto=('delta', 'sum'),
    )
    descriptivo = descriptivo.assign(volatilidad_pct=descriptivo['volatilidad_pct'] * 100)

    # Turnover: suma de |cambio de posición| DENTRO de cada ticker.
    # El NaN inicial de la posición es "fuera del mercado" (política del Día 5).
    pos = df['senal_ejecutable'].fillna(0)
    turnover = pos.groupby(g).diff().abs().groupby(g).sum()

    resumen = descriptivo.join(metricas)
    resumen = resumen.assign(
        exceso_vs_bh_pp=resumen['retorno_total_pct'] - resumen['retorno_buyhold_pct'],
        velas_por_cambio=resumen['velas'] / resumen['num_cambios_senal'].replace(0, np.nan),
        turnover=turnover,
        costo_aprox_pct=turnover * fee_pct,
    )
    return resumen.assign(
        retorno_neto_aprox_pct=resumen['retorno_total_pct'] - resumen['costo_aprox_pct']
    )


def matriz_correlacion(df_long: pd.DataFrame, columna: str = 'retorno') -> pd.DataFrame:
    """Correlación de `columna` entre activos.

    Pivota de formato long a wide (una columna por ticker, filas alineadas por
    timestamp) — la operación inversa al concat del Día 3 — y correlaciona.
    Se usa pivot (no pivot_table) a propósito: si hubiera dos filas con el
    mismo (timestamp, ticker), pivot FALLA en voz alta en vez de promediarlas
    en silencio.
    """
    nombre_indice = df_long.index.name or 'index'
    wide = df_long.reset_index().pivot(index=nombre_indice, columns='ticker', values=columna)
    wide.columns.name = None
    return wide.corr()


def veredicto(resumen: pd.DataFrame, fee_pct: float = 0.10,
              umbral_rotacion: float = UMBRAL_ROTACION_VELAS) -> list[str]:
    """Traduce la tabla resumen a conclusiones en texto, una por activo + una global."""
    lineas: list[str] = []
    # Loop sobre ACTIVOS (3 filas), no sobre velas: permitido.
    for ticker, f in resumen.iterrows():
        supero = f['exceso_vs_bh_pp'] > 0
        rotacion = 'ALTA' if f['velas_por_cambio'] < umbral_rotacion else 'moderada'
        neto_supera = f['retorno_neto_aprox_pct'] > f['retorno_buyhold_pct']
        lineas += [
            f"{ticker}: estrategia {f['retorno_total_pct']:+.2f}% vs buy & hold "
            f"{f['retorno_buyhold_pct']:+.2f}% -> {'SUPERO' if supero else 'NO supero'} "
            f"({f['exceso_vs_bh_pp']:+.2f} pp) | max DD {f['max_drawdown_pct']:.2f}% "
            f"vs {f['max_drawdown_bh_pct']:.2f}%",
            f"    rotacion: {int(f['num_cambios_senal'])} cambios en {int(f['velas'])} velas "
            f"(1 cada {f['velas_por_cambio']:.1f} velas) -> {rotacion}",
            f"    tras costos aprox. ({fee_pct}% por unidad, turnover {f['turnover']:.0f}): "
            f"{f['retorno_neto_aprox_pct']:+.2f}% -> "
            f"{'sigue superando' if neto_supera else 'NO supera'} al buy & hold",
        ]

    n = len(resumen)
    antes = int((resumen['exceso_vs_bh_pp'] > 0).sum())
    despues = int((resumen['retorno_neto_aprox_pct'] > resumen['retorno_buyhold_pct']).sum())
    lineas += [
        "",
        f"GLOBAL: {antes}/{n} activos superan al buy & hold antes de costos; "
        f"{despues}/{n} despues de costos aproximados.",
        "Nota: con datos sinteticos (random walk sin tendencia) la ventaja esperada "
        "de CUALQUIER estrategia es cero. Un 'exito' aqui es ruido hasta que la "
        "validacion walk-forward del Mes 4 diga lo contrario.",
    ]
    return lineas


def _imprimir(resumen: pd.DataFrame, corr: pd.DataFrame, lineas: list[str]) -> None:
    cols_desc = ['velas', 'precio_inicial', 'precio_final', 'volatilidad_pct',
                 'rango_promedio', 'volumen_total', 'delta_neto']
    cols_bt = ['retorno_total_pct', 'retorno_buyhold_pct', 'exceso_vs_bh_pp',
               'max_drawdown_pct', 'max_drawdown_bh_pct', 'win_rate_dias_pct',
               'num_cambios_senal', 'velas_por_cambio', 'costo_aprox_pct',
               'retorno_neto_aprox_pct']
    with pd.option_context('display.width', 160, 'display.max_columns', 20):
        print("\n=== RESUMEN DESCRIPTIVO ===")
        print(resumen[cols_desc].T.round(3))
        print("\n=== DESEMPENO DEL BACKTEST ===")
        print(resumen[cols_bt].T.round(2))
        print("\n=== CORRELACION DE RETORNOS ===")
        print(corr.round(3))
    print("\n=== VEREDICTO ===")
    for linea in lineas:
        print(linea)


def reporte_portafolio(df_long: pd.DataFrame, metricas: pd.DataFrame,
                       fee_pct: float = 0.10, imprimir: bool = True) -> dict:
    """Genera el reporte completo del portafolio.

    Returns:
        dict con 'resumen' (DataFrame), 'correlacion' (DataFrame) y
        'veredicto' (lista de strings).
    """
    resumen = tabla_resumen(df_long, metricas, fee_pct)
    corr = matriz_correlacion(df_long)
    lineas = veredicto(resumen, fee_pct)
    if imprimir:
        _imprimir(resumen, corr, lineas)
    return {'resumen': resumen, 'correlacion': corr, 'veredicto': lineas}