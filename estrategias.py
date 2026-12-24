"""
estrategias.py — Módulo 11: las dos estrategias de la etapa 3.

Cada función recibe las velas de 1 hora con sus indicadores y devuelve una
copia con la columna `senal` en 0 o 1. Las reglas están aprobadas en
docs/HIPOTESIS.md; cambiar cualquier cosa de este archivo cuenta como una
variante nueva en el registro.

La columna ATR14 es el ATR que usa el motor para poner el stop. FVG usa el de
1 hora, que ya viene en las velas. Tendencia lo reemplaza por el ATR diario.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _atr_diario(g: pd.DataFrame) -> np.ndarray:
    """ATR de los últimos 14 días COMPLETOS, repetido en cada hora del día siguiente.

    El shift(1) es lo que evita usar el futuro: durante el día D solo se conoce
    lo ocurrido hasta el final del día D-1.
    """
    dia = g.resample('1D').agg({'high': 'max', 'low': 'min', 'close': 'last'})
    previo = dia['close'].shift(1)
    rango = pd.concat([dia['high'] - dia['low'], (dia['high'] - previo).abs(), (dia['low'] - previo).abs()],
                      axis=1).max(axis=1)
    atr = rango.rolling(14).mean().shift(1)
    return atr.reindex(g.index.normalize()).to_numpy()


def tendencia(df_long: pd.DataFrame, velas_entrada: int, velas_salida: int) -> pd.DataFrame:
    """Compra al superar el máximo reciente y sale al perder el mínimo reciente.

    Args:
        velas_entrada: cuántas velas ANTERIORES forman el máximo que hay que superar.
        velas_salida: cuántas velas ANTERIORES forman el mínimo que apaga la señal.
    """
    partes = []
    for _, g in df_long.groupby('ticker'):
        g = g.sort_index()
        techo = g['high'].rolling(velas_entrada).max().shift(1).to_numpy()
        suelo = g['low'].rolling(velas_salida).min().shift(1).to_numpy()
        cierre = g['close'].to_numpy()
        senal, encendida = np.zeros(len(g), dtype=int), False
        for i in range(len(g)):
            if not encendida:
                encendida = cierre[i] > techo[i]        # con NaN da False: aún no hay historia
            elif cierre[i] < suelo[i]:
                encendida = False
            senal[i] = encendida
        partes.append(g.assign(senal=senal, ATR14=_atr_diario(g)))
    return pd.concat(partes)


def fvg(df_long: pd.DataFrame, tamano_minimo: float, vigencia: int, permanencia: int) -> pd.DataFrame:
    """Compra cuando el precio vuelve a un hueco alcista (Fair Value Gap) y lo respeta.

    Hueco: el mínimo de la vela i queda por encima del máximo de la vela i-2.
    Se conoce al cierre de la vela i, y desde la siguiente se puede usar.

    Args:
        tamano_minimo: tamaño del hueco, en veces el ATR de 1 hora de la vela i.
        vigencia: velas durante las que el hueco sirve después de formarse.
        permanencia: velas que dura la señal como máximo.
    """
    partes = []
    for _, g in df_long.groupby('ticker'):
        g = g.sort_index()
        alto, bajo, cierre, atr = (g[c].to_numpy() for c in ['high', 'low', 'close', 'ATR14'])
        senal = np.zeros(len(g), dtype=int)
        hueco: tuple[float, float, int] | None = None       # (borde inferior, borde superior, vela)
        encendida_en, borde_inferior = None, np.nan
        for i in range(2, len(g)):
            if encendida_en is not None:
                if cierre[i] < borde_inferior or i - encendida_en >= permanencia:
                    encendida_en = None
            elif hueco is not None:
                inferior, superior, formado = hueco
                if i - formado > vigencia or cierre[i] <= inferior:
                    hueco = None
                elif bajo[i] <= superior:
                    encendida_en, borde_inferior, hueco = i, inferior, None

            if encendida_en is not None:
                senal[i] = 1                                # con la señal encendida se ignoran huecos nuevos
            elif bajo[i] > alto[i - 2] and bajo[i] - alto[i - 2] >= tamano_minimo * atr[i]:
                hueco = (alto[i - 2], bajo[i], i)           # el más reciente reemplaza al anterior
        partes.append(g.assign(senal=senal))
    return pd.concat(partes)
