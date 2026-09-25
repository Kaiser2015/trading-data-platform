"""
main.py — Orquestador de la Professional Trading Data Analysis Platform.

Ejecuta el pipeline completo de punta a punta:

    ticks -> OHLCV (5min y 1h) -> indicadores -> contexto 1h -> señales
          -> backtest vectorizado -> portafolio OOP (fills) -> conciliación
          -> reporte -> tests -> benchmark del checkpoint

Uso:
    python main.py
"""
from __future__ import annotations

import logging
import time

import numpy as np
import pandas as pd

import tests
from analytics import agregar_indicadores, contexto_multi_timeframe
from data_engine import benchmark_ingestion, generar_ticks, ticks_a_ohlcv
from estrategia import backtest, generar_senales
from modelos import Portafolio
from reporte import reporte_portafolio

N_TICKS = 1_000_000
CASH_INICIAL = 100_000.0


def _titulo(texto: str) -> None:
    print(f"\n{'=' * 70}\n{texto}\n{'=' * 70}")


def simular_portafolio(df: pd.DataFrame,
                       cash_inicial: float = CASH_INICIAL) -> tuple[Portafolio, pd.DataFrame]:
    """Convierte las señales del backtest en fills y los procesa en un Portafolio.

    Puente entre los dos mundos del proyecto: el backtest vectorizado (toda la
    historia de una vez) y el Portafolio orientado a eventos (un fill a la vez).

    Regla de ejecución, idéntica a la del backtest: cuando la señal CAMBIA al
    cierre de la vela t, la orden se ejecuta a ese close, y la nueva posición
    gana o pierde desde la vela t+1. Eso es exactamente lo que modela el
    shift(1) del backtest (senal_ejecutable[t+1] = senal[t]).

    El tamaño del fill es la diferencia de señal: de 0 a +1 compra 1 unidad;
    de +1 a -1 vende 2 (cierra el long y abre el short).

    Args:
        df: salida de backtest() en formato long, ordenada por tiempo.
        cash_inicial: efectivo inicial del portafolio.

    Returns:
        (portafolio con todos los fills procesados, DataFrame de fills).
    """
    qty_fill = df.groupby('ticker')['senal'].diff().fillna(0).to_numpy()
    hay_fill = qty_fill != 0
    fills = df.loc[hay_fill, ['ticker', 'close']].assign(qty=qty_fill[hay_fill])

    portafolio = Portafolio(cash_inicial)
    # Loop sobre EVENTOS (~100 fills), no sobre velas: los fills son
    # secuenciales por naturaleza, cada uno depende del estado anterior.
    for fill in fills.itertuples():
        portafolio.procesar_fill(fill.ticker, fill.qty, fill.close)
    return portafolio, fills


def conciliar(df: pd.DataFrame, portafolio: Portafolio,
              precios_finales: dict[str, float]) -> pd.DataFrame:
    """Compara el P&L del Portafolio OOP contra el P&L lineal del backtest.

    Son dos implementaciones independientes de la misma estrategia (1 unidad
    por señal). Si la contabilidad de ambas es correcta, deben coincidir al
    centavo. Nota: esto NO es la curva de equity del backtest, que reinvierte
    el capital (cumprod); aquí se compara P&L lineal en unidades de precio.

    Returns:
        DataFrame por ticker con ambos P&L, la diferencia y si coinciden.
    """
    g = df['ticker']
    pnl_vectorizado = (df['senal_ejecutable'].fillna(0)
                       * df.groupby('ticker')['close'].diff()).groupby(g).sum()
    pnl_oop = pd.Series({
        symbol: pos.pnl_realizado + pos.pnl_no_realizado(precios_finales[symbol])
        for symbol, pos in portafolio.posiciones.items()
    })
    tabla = pd.DataFrame({'pnl_oop': pnl_oop, 'pnl_vectorizado': pnl_vectorizado})
    tabla['diferencia'] = tabla['pnl_oop'] - tabla['pnl_vectorizado']
    tabla['coinciden'] = np.isclose(tabla['pnl_oop'], tabla['pnl_vectorizado'])
    return tabla


def main() -> None:
    # WARNING oculta el log de cada fill; cambia a INFO para verlos todos.
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(name)s: %(message)s')
    t_inicio = time.perf_counter()

    _titulo("1. DATOS: ticks -> velas de 5min y 1h")
    ticks = generar_ticks(N_TICKS)
    ohlcv_5m = ticks_a_ohlcv(ticks, '5min')
    ohlcv_1h = ticks_a_ohlcv(ticks, '1h')
    print(f"{len(ticks):,} ticks | desde {ticks['timestamp'].min()} hasta {ticks['timestamp'].max()}")
    print(f"velas 5min: {len(ohlcv_5m):,} | velas 1h: {len(ohlcv_1h):,}")

    _titulo("2. INDICADORES + contexto de 1h (sin lookahead)")
    ind_5m = agregar_indicadores(ohlcv_5m)
    ind_1h = agregar_indicadores(ohlcv_1h)
    ind_5m = contexto_multi_timeframe(ind_5m, ind_1h, ['SMA20', 'EMA20'], sufijo='_1h')
    con_contexto = ind_5m['SMA20_1h'].notna().sum()
    print(f"columnas: {list(ind_5m.columns)}")
    print(f"velas 5min con SMA20 de 1h disponible: {con_contexto:,} de {len(ind_5m):,} "
          f"(la SMA20 de 1h necesita 20 horas de historia)")

    _titulo("3. SEÑALES Y BACKTEST")
    df, metricas = backtest(generar_senales(ind_5m))
    print(metricas.round(2).to_string())

    _titulo("4. PORTAFOLIO OOP: señales -> fills -> posiciones")
    portafolio, fills = simular_portafolio(df)
    precios_finales = df.groupby('ticker')['close'].last().to_dict()
    equity = portafolio.equity(precios_finales)
    print(f"fills procesados: {len(fills)} | cash inicial: {CASH_INICIAL:,.2f} | "
          f"equity final: {equity:,.2f} ({equity - CASH_INICIAL:+,.2f})")
    for symbol, pos in portafolio.posiciones.items():
        print(f"  {symbol}: qty={pos.qty:+.0f} | P&L realizado {pos.pnl_realizado:+,.2f} | "
              f"no realizado {pos.pnl_no_realizado(precios_finales[symbol]):+,.2f}")

    print("\nConciliación OOP vs backtest vectorizado (P&L lineal, 1 unidad):")
    tabla = conciliar(df, portafolio, precios_finales)
    print(tabla.round(4).to_string())
    print("  -> las dos implementaciones COINCIDEN" if tabla['coinciden'].all()
          else "  -> ¡NO COINCIDEN! Revisa el puente señal -> fill o la contabilidad de Posicion")

    _titulo("5. REPORTE DEL PORTAFOLIO")
    reporte_portafolio(df, metricas)

    _titulo("6. TESTS")
    fallos = tests._correr_todos()

    _titulo("7. BENCHMARK DEL CHECKPOINT (1M ticks -> OHLCV en < 5 s)")
    b = benchmark_ingestion(N_TICKS)
    print(f"{b['n_ticks']:,} ticks en {b['segundos']:.3f} s -> {b['ticks_por_segundo']:,.0f} ticks/s")
    print(f"meta < 5 s: {'CUMPLIDA' if b['cumple_meta'] else 'NO CUMPLIDA'} "
          f"(margen: {5 / b['segundos']:.0f}x más rápido de lo exigido)")

    _titulo("RESUMEN")
    print(f"tests: {'todos pasan' if fallos == 0 else f'{fallos} con problemas'} | "
          f"conciliación: {'OK' if tabla['coinciden'].all() else 'FALLA'} | "
          f"benchmark: {'OK' if b['cumple_meta'] else 'FALLA'} | "
          f"tiempo total: {time.perf_counter() - t_inicio:.1f} s")


if __name__ == '__main__':
    main()