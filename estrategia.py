"""
estrategia.py — Módulo 4: señales y backtest vectorizado multi-activo.

La estrategia de ejemplo combina precio vs VWAP diario con la pendiente de la
SMA20. El backtest aplica la señal sin lookahead y calcula métricas por ticker.

Mes 1:    generar_senales, backtest (sin costos, 1 unidad, long y short).
Etapa 2:  solo_comprado, backtest_realista, conciliar_realista (con costos,
          tamaño según el riesgo, comprado o fuera).
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass

import numpy as np
import pandas as pd

from costos import Costos
from modelos import Portafolio
from riesgo import MARGEN, Riesgo, alcanza, calcular_compra, debe_detenerse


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


# =============================================================================
# ETAPA 2 — Backtest con costos, tamaño según el riesgo y sin ventas en corto
# =============================================================================

CAPITAL_INICIAL = 10_000.0          # USDT simulados, una cuenta separada por activo
VELAS_POR_ANIO = 24 * 365           # velas de 1 hora; cripto opera todos los días


@dataclass(frozen=True)
class Resultado:
    """Lo que devuelve backtest_realista().

    Attributes:
        curva: una fila por vela: ticker, close, cantidad, capital (al cierre).
        ejecuciones: una fila por compra o venta: ticker, lado, motivo,
            cantidad (+ compra, - venta), precio (con deslizamiento), comision.
        operaciones: una fila por operación CERRADA (compra + venta).
        metricas: una fila por ticker.
    """
    curva: pd.DataFrame
    ejecuciones: pd.DataFrame
    operaciones: pd.DataFrame
    metricas: pd.DataFrame


def solo_comprado(df_long: pd.DataFrame) -> pd.DataFrame:
    """Convierte las ventas en corto (-1) en "fuera del mercado" (0).

    En Binance spot no se puede vender lo que no se tiene.
    """
    return df_long.assign(senal=df_long['senal'].clip(lower=0))


def _simular_activo(v: pd.DataFrame, capital_inicial: float, costos: Costos,
                    riesgo: Riesgo) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[dict], pd.Timestamp | None]:
    """Recorre las velas de UN activo en orden y decide como lo haría el bot.

    En cada vela solo conoce la señal y el ATR de la vela ANTERIOR, ya cerrada.
    Es un loop a propósito: el tamaño de cada compra depende del capital que
    dejaron las anteriores, así que no se puede vectorizar.

    Returns:
        (capital al cierre, cantidad al cierre, si estuvo comprado en algún momento
        de la vela, ejecuciones, fecha de parada o None)
    """
    tiempo = v.index
    apertura, minimo, cierre = (v[c].tolist() for c in ['open', 'low', 'close'])
    senal, atr = v['senal'].tolist(), v['ATR14'].tolist()
    operable = (v['n_trades'] > 0).tolist()

    efectivo, cantidad, stop = capital_inicial, 0.0, math.nan
    maximo = capital_inicial
    bloqueado = False                       # tras un stop, espera a que la señal pase por 0
    parada: pd.Timestamp | None = None      # vela en la que se superó la caída máxima
    ejecuciones: list[dict] = []
    curva_capital, curva_cantidad = np.empty(len(v)), np.empty(len(v))
    expuesto = np.zeros(len(v), dtype=bool)
    # El azar se fija por vela, no por orden de llegada: la misma semilla da el
    # mismo destino a cada vela aunque cambien las operaciones anteriores.
    azar = np.random.default_rng([costos.semilla, zlib.crc32(str(v['ticker'].iloc[0]).encode())])
    al_minimo = (azar.random(len(v)) < costos.prob_stop_al_minimo).tolist()

    def ejecutar(i: int, qty: float, precio: float, motivo: str) -> None:
        nonlocal efectivo, cantidad
        comision = costos.cobrar(qty, precio)
        efectivo -= qty * precio + comision
        cantidad += qty
        ejecuciones.append({'timestamp': tiempo[i], 'lado': 'compra' if qty > 0 else 'venta',
                            'motivo': motivo, 'cantidad': qty, 'precio': precio, 'comision': comision})

    for i in range(len(v)):
        if i > 0:
            quiere_comprado = senal[i - 1] == 1
            if not quiere_comprado:
                bloqueado = False

            if operable[i]:
                # 1) En la apertura: obedecer la señal de la vela anterior
                if cantidad > 0 and (parada is not None or not quiere_comprado):
                    ejecutar(i, -cantidad, costos.precio_venta(apertura[i]),
                             'parada' if parada is not None else 'señal')
                elif cantidad == 0 and quiere_comprado and not bloqueado and parada is None:
                    qty, nuevo_stop = calcular_compra(efectivo, efectivo, apertura[i], atr[i - 1], costos, riesgo)
                    if qty > 0:
                        ejecutar(i, qty, costos.precio_compra(apertura[i]), 'señal')
                        stop = nuevo_stop

            expuesto[i] = cantidad > 0      # ya obedeció la apertura; el stop viene después

            # 2) Durante la vela: salida de emergencia. Si abrió por debajo del
            #    stop, se vende a la apertura, que es peor.
            if operable[i] and cantidad > 0 and alcanza(minimo[i], stop):
                if alcanza(apertura[i], stop) and (not al_minimo[i] or minimo[i] == apertura[i]):
                    expuesto[i] = False     # se vendió en la apertura, igual que con la señal
                referencia = minimo[i] if al_minimo[i] else min(apertura[i], stop)
                ejecutar(i, -cantidad, costos.precio_venta(referencia), 'stop')
                bloqueado = True

        # 3) Al cierre: valorar la cuenta y revisar la caída máxima
        capital = efectivo + cantidad * cierre[i]
        maximo = max(maximo, capital)
        if parada is None and debe_detenerse(capital, maximo, riesgo):
            parada = tiempo[i]
        curva_capital[i], curva_cantidad[i] = capital, cantidad

    return curva_capital, curva_cantidad, expuesto, ejecuciones, parada


def _armar_operaciones(ejecuciones: pd.DataFrame) -> pd.DataFrame:
    """Une cada compra con su venta. Una compra todavía abierta no aparece."""
    columnas = ['ticker', 'entrada', 'salida', 'motivo_salida', 'cantidad',
                'precio_entrada', 'precio_salida', 'comisiones', 'ganancia', 'retorno_pct']
    filas = []
    for ticker, g in ejecuciones.groupby('ticker'):
        compras, ventas = g[g['cantidad'] > 0], g[g['cantidad'] < 0]
        for (t0, c), (t1, s) in zip(compras.iterrows(), ventas.iterrows()):
            comisiones = c['comision'] + s['comision']
            invertido = c['cantidad'] * c['precio']
            ganancia = c['cantidad'] * (s['precio'] - c['precio']) - comisiones
            filas.append([ticker, t0, t1, s['motivo'], c['cantidad'], c['precio'], s['precio'],
                          comisiones, ganancia, ganancia / invertido * 100])
    return pd.DataFrame(filas, columns=columnas)


def _metricas_activo(v: pd.DataFrame, capital: np.ndarray, cantidad: np.ndarray, expuesto: np.ndarray,
                     ops: pd.DataFrame, comision_total: float, parada: pd.Timestamp | None,
                     capital_inicial: float, costos: Costos) -> dict:
    curva = pd.Series(capital)
    retornos = curva.pct_change().dropna()
    desviacion = retornos.std()
    ganadas, perdidas = ops.loc[ops['ganancia'] > 0, 'ganancia'], ops.loc[ops['ganancia'] <= 0, 'ganancia']

    # Comprar y mantener: todo el capital en la primera vela con mercado, pagando
    # los mismos costos de entrada
    con_mercado = v[(v['n_trades'] > 0).cummax()]
    if con_mercado.empty:
        curva_bh = pd.Series([1.0])
    else:
        pago = costos.precio_compra(con_mercado['open'].iloc[0]) * (1 + costos.comision)
        curva_bh = pd.Series(np.r_[1.0, con_mercado['close'].to_numpy() / pago])

    def caida_pct(c: pd.Series) -> float:
        return float((c / c.cummax() - 1).min() * 100)

    return {
        'retorno_total_pct': (capital[-1] / capital_inicial - 1) * 100,
        'retorno_buyhold_pct': (curva_bh.iloc[-1] - 1) * 100,
        'max_drawdown_pct': caida_pct(pd.Series(np.r_[capital_inicial, capital])),
        'max_drawdown_bh_pct': caida_pct(curva_bh),
        'sharpe_anual': retornos.mean() / desviacion * math.sqrt(VELAS_POR_ANIO) if desviacion > 0 else 0.0,
        'num_operaciones': len(ops),
        'ganancia_media': ops['ganancia'].mean() if len(ops) else 0.0,
        'profit_factor': ganadas.sum() / -perdidas.sum() if perdidas.sum() < 0 else math.nan,
        'win_rate_pct': len(ganadas) / len(ops) * 100 if len(ops) else 0.0,
        'salidas_por_stop': int((ops['motivo_salida'] == 'stop').sum()),
        'tiempo_comprado_pct': float(expuesto.mean() * 100),
        'comision_total': comision_total,
        'capital_final': capital[-1],
        'posicion_abierta': bool(cantidad[-1] > 0),
        'detenido_el': '' if parada is None else str(parada),
    }


def _validar_entrada(df_long: pd.DataFrame, capital_inicial: float) -> None:
    """Rechaza todo lo que haría perder una vela o una salida sin avisar.

    Raises:
        ValueError: con el primer problema encontrado.
    """
    if not (math.isfinite(capital_inicial) and capital_inicial > 0):
        raise ValueError(f"el capital inicial debe ser positivo: {capital_inicial}")
    if df_long.empty:
        raise ValueError("no hay velas")
    if df_long['ticker'].isna().any() or (df_long['ticker'].astype(str).str.strip() == '').any():
        raise ValueError("hay velas sin activo: groupby las descartaría en silencio")
    if not isinstance(df_long.index, pd.DatetimeIndex) or df_long.index.hasnans:
        raise ValueError("hay velas sin fecha")
    if not df_long['senal'].isin([0, 1]).all():
        raise ValueError("backtest_realista solo acepta señales 0 y 1: usa solo_comprado() antes")
    if pd.MultiIndex.from_arrays([df_long['ticker'], df_long.index]).has_duplicates:
        raise ValueError("hay velas duplicadas: el mismo activo aparece dos veces a la misma hora")
    numeros = df_long[['open', 'low', 'close', 'n_trades']].to_numpy('float64')
    if not (np.isfinite(numeros).all() and (numeros[:, :3] > 0).all() and (numeros[:, 3] >= 0).all()):
        raise ValueError("hay precios vacíos, infinitos, cero o negativos, o n_trades inválido")
    if (numeros[:, 1] > numeros[:, [0, 2]].min(axis=1) * (1 + MARGEN)).any():
        raise ValueError("hay velas con un mínimo mayor que su apertura o su cierre")
    for ticker, g in df_long.groupby('ticker'):
        pasos = np.diff(np.sort(g.index.to_numpy('datetime64[ns]')))
        if len(pasos) and (pasos != pasos[0]).any():
            raise ValueError(f"a {ticker} le faltan velas: usa completar_grilla() antes")


def backtest_realista(df_long: pd.DataFrame, capital_inicial: float = CAPITAL_INICIAL,
                      costos: Costos = Costos(), riesgo: Riesgo = Riesgo()) -> Resultado:
    """Backtest con costos, tamaño según el riesgo y sin ventas en corto.

    Reglas, vela por vela (cada activo tiene su propia cuenta):
      1. La señal y el ATR de una vela se usan en la apertura de la SIGUIENTE.
      2. Si la señal es 1 y no hay posición, compra (ver riesgo.calcular_compra).
      3. Si la señal es 0 y hay posición, vende todo.
      4. Si el mínimo de la vela toca el stop, vende ahí, incluso en la misma
         vela de la compra. No vuelve a comprar hasta que la señal pase por 0.
         Límite del modelo: dentro de una vela de 1 hora no se sabe si el precio
         saltó por debajo del stop. Ver Costos.prob_stop_al_minimo.
      5. Si al cierre el capital cayó hasta el límite, vende en la siguiente
         apertura y no opera más.
      6. En velas sin operaciones (n_trades == 0) no se compra ni se vende: son
         horas en que Binance estuvo parado o nadie operó, y una orden real
         tampoco se habría llenado.
      7. Una posición abierta al final se valora al último cierre, sin venderla.

    Args:
        df_long: formato long con open, low, close, n_trades, ATR14 y senal
            (solo 0 y 1; ver solo_comprado). No se modifica.

    Returns:
        Resultado con curva, ejecuciones, operaciones y metricas.

    Raises:
        ValueError: si los datos no son confiables (ver _validar_entrada).
    """
    _validar_entrada(df_long, capital_inicial)

    curvas, ejecuciones, metricas, por_activo = [], [], {}, {}
    for ticker, v in df_long.groupby('ticker'):
        v = v.sort_index()
        capital, cantidad, expuesto, ejec, parada = _simular_activo(v, capital_inicial, costos, riesgo)
        curvas.append(pd.DataFrame({'ticker': ticker, 'close': v['close'], 'cantidad': cantidad,
                                    'capital': capital}, index=v.index))
        ejecuciones += [{'ticker': ticker, **e} for e in ejec]
        por_activo[ticker] = (v, capital, cantidad, expuesto, parada)

    df_ejec = pd.DataFrame(ejecuciones, columns=['timestamp', 'ticker', 'lado', 'motivo',
                                                 'cantidad', 'precio', 'comision']).set_index('timestamp')
    ops = _armar_operaciones(df_ejec)
    for ticker, (v, capital, cantidad, expuesto, parada) in por_activo.items():
        comision = df_ejec.loc[df_ejec['ticker'] == ticker, 'comision'].sum()
        metricas[ticker] = _metricas_activo(v, capital, cantidad, expuesto, ops[ops['ticker'] == ticker],
                                            comision, parada, capital_inicial, costos)
    return Resultado(pd.concat(curvas), df_ejec, ops, pd.DataFrame(metricas).T)


def conciliar_realista(r: Resultado, capital_inicial: float = CAPITAL_INICIAL) -> pd.DataFrame:
    """Recalcula la ganancia por otros dos caminos y exige que coincidan.

      - Motor:       capital final - capital inicial (lleva la cuenta en efectivo).
      - Portafolio:  la clase del Mes 1 procesa las mismas ejecuciones y lleva
                     la cuenta por precio promedio; luego se restan comisiones.
      - Vela a vela: suma de cantidad * cambio de precio, sin mirar el efectivo.

    Esto comprueba la CONTABILIDAD. No comprueba que las reglas de entrada y
    salida sean las correctas: de eso se encargan los tests y la réplica externa.
    """
    filas = {}
    for ticker, c in r.curva.groupby('ticker'):
        e = r.ejecuciones[r.ejecuciones['ticker'] == ticker]
        motor = c['capital'].iloc[-1] - capital_inicial

        portafolio = Portafolio(capital_inicial)
        for fila in e.itertuples():
            portafolio.procesar_fill(ticker, fila.cantidad, fila.precio)
        ultimo = c['close'].iloc[-1]
        oop = sum(p.pnl_realizado + p.pnl_no_realizado(ultimo)
                  for p in portafolio.posiciones.values()) - e['comision'].sum()

        # Lo que ya se tenía gana el cambio de cierre a cierre; lo operado en la
        # vela gana desde su precio de ejecución hasta el cierre.
        previas = c['cantidad'].shift(1).fillna(0) * c['close'].diff().fillna(0)
        cierre_vela = c['close'].reindex(e.index).to_numpy()
        operadas = e['cantidad'].to_numpy() * (cierre_vela - e['precio'].to_numpy()) - e['comision'].to_numpy()
        vela_a_vela = previas.sum() + operadas.sum()

        filas[ticker] = {'motor': motor, 'portafolio': oop, 'vela_a_vela': vela_a_vela,
                         'coinciden': bool(np.allclose([oop, vela_a_vela], motor, rtol=0, atol=1e-6))}
    return pd.DataFrame(filas).T
