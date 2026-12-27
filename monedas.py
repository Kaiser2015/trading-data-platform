"""
monedas.py — Módulo 13: qué monedas entran cada mes en la ronda 2.

Aplica las reglas aprobadas en docs/HIPOTESIS_RONDA2.md. No usa internet:
recibe las velas de 1 hora de cada par y decide. También las guarda y las lee.

Un mismo nombre puede ser dos monedas distintas. LUNA colapsó en mayo de 2022,
dejó de operar y volvió con el mismo nombre. Por eso todo el sistema trabaja
con objetos `Moneda` y no con nombres: la segunda LUNA se llama 'LUNA.2'.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from riesgo import MARGEN

HORA = pd.Timedelta(hours=1)
DIA = pd.Timedelta(days=1)

DIAS_VOLUMEN = 30               # ventana de la mediana del volumen
DIAS_EDAD = 60                  # antigüedad mínima
CAMBIO_MINIMO = 0.002           # por debajo, se comporta como una moneda atada a otra
HORAS_SIN_OPERAR = 72           # seguidas: deja de ser la misma moneda
SALTO_MAXIMO = 5.0              # de una vela a la siguiente: tampoco es la misma

GRANDES = ('BTC', 'ETH')        # pagan menos deslizamiento y son la comparación
PRECIOS = ['open', 'high', 'low', 'close']
ACTIVIDAD = ['volumen_usdt', 'compra_usdt', 'n_trades']

BYTES_POR_ARCHIVO = 200_000_000


def _apalancadas() -> set[str]:
    con_up_down = ('1INCH AAVE ADA BCH BNB BTC DOT EOS ETH FIL LINK LTC SUSHI SXP TRX UNI XLM XRP XTZ YFI').split()
    con_bull_bear = 'BNB EOS ETH XRP'.split()
    return ({b + lado for b in con_up_down for lado in ('UP', 'DOWN')}
            | {b + lado for b in [*con_bull_bear, ''] for lado in ('BULL', 'BEAR')})


# Anexo de docs/HIPOTESIS_RONDA2.md: 29 + 50 + 4 = 83 pares
ATADAS = frozenset('AEUR AUD BFUSD BKRW BUSD DAI EUR EURI FDUSD GBP KGST PAX PAXG RLUSD RWUSD SUSD TUSD U USD1 USDC '
                   'USDE USDP USDS USDSB USDSOLD UST USTC XAUT XUSD'.split())
APALANCADAS = frozenset(_apalancadas())
COPIAS = frozenset('BETH BNSOL WBETH WBTC'.split())
EXCLUIDAS = ATADAS | APALANCADAS | COPIAS


def supera(valor: float | np.ndarray, limite: float | np.ndarray, escala: float = 0) -> bool | np.ndarray:
    """valor > limite, sin tomar por superación una igualdad que movió el redondeo.

    Para Python, 2.85 > 0.57 * 5 es cierto, porque 0.57 * 5 le da 2.8499999999999996.
    Los límites de las reglas se comparan con esta función, con al_menos o con
    riesgo.alcanza, nunca con > o < directo.

    Args:
        escala: tamaño de las cifras de donde sale `valor`. Hace falta cuando el
            límite puede ser cero, porque el margen es una parte del límite. Una
            cuenta de 20.000 que queda igual puede dar 0.000000000004 de ganancia.
    """
    return valor > limite + MARGEN * np.maximum(np.abs(limite), escala)


def al_menos(valor: float | np.ndarray, limite: float | np.ndarray) -> bool | np.ndarray:
    """valor >= limite, con el mismo cuidado que supera(). Una cifra indefinida no alcanza ningún límite."""
    return valor >= limite - MARGEN * np.abs(limite)


def operaciones_invalidas(operaciones: pd.Series) -> np.ndarray:
    """Dónde un número de operaciones falta o no es un entero desde cero.

    Se mira antes de convertirlo a entero: la conversión borra la fracción, y la
    vela quedaría como una hora sin mercado.
    """
    n = operaciones.to_numpy(dtype=float, na_value=np.nan)
    with np.errstate(invalid='ignore'):                     # infinito no tiene resto: sale NaN, que tampoco es entero
        return ~((n >= 0) & (n % 1 == 0))


@dataclass(frozen=True)
class Moneda:
    """Las velas de una moneda, desde su primera operación hasta que muere.

    Attributes:
        nombre: 'LUNA' la primera vez que aparece ese nombre, 'LUNA.2' la segunda.
        velas: grilla completa de horas. Las horas sin operaciones llevan el
            último precio y actividad cero.
        muere: hora a cuyo cierre una posición abierta se da por perdida. None
            si sigue operando al final de los datos.
        motivo: 'sin operar', 'salto' o ''.
    """
    nombre: str
    velas: pd.DataFrame
    muere: pd.Timestamp | None
    motivo: str = ''


def _completar(tramo: pd.DataFrame, hasta: pd.Timestamp) -> pd.DataFrame:
    """Rellena las horas que faltan con el último cierre y actividad cero."""
    g = tramo.reindex(pd.date_range(tramo.index[0], hasta, freq=HORA, name='timestamp'))
    g['close'] = g['close'].ffill()
    for col in ['open', 'high', 'low']:
        g[col] = g[col].fillna(g['close'])
    return g.fillna({c: 0 for c in ACTIVIDAD}).astype({'n_trades': 'int64'})


def separar_monedas(nombre: str, velas: pd.DataFrame, fin: pd.Timestamp) -> list[Moneda]:
    """Parte las velas de un par en las monedas distintas que usaron ese nombre.

    Lo que sigue es otra moneda en dos casos:
      - Pasan 72 horas seguidas sin operaciones. La anterior muere al cumplirse
        la hora 72.
      - Una vela abre a más de 5 veces el cierre de la anterior, como cuando
        cambian mil fichas viejas por una nueva. La anterior muere en esa hora.

    Args:
        velas: velas publicadas del par, ordenadas y sin duplicados, con open,
            high, low, close, volumen_usdt, compra_usdt y n_trades.
        fin: última hora de los datos. Una moneda que dejó de operar hace menos
            de 72 horas todavía no ha muerto.

    Raises:
        ValueError: si un número de operaciones falta o no es un entero desde
            cero (ver operaciones_invalidas), si falta otro valor de una vela con
            operaciones, o si las horas están repetidas o en desorden.
    """
    if operaciones_invalidas(velas['n_trades']).any():
        raise ValueError(f"{nombre}: hay un número de operaciones que falta o no es un entero desde cero")
    v = velas.loc[velas['n_trades'] > 0, PRECIOS + ACTIVIDAD]
    if v.empty:
        return []
    if not (np.isfinite(v.to_numpy(float)).all() and velas.index.is_unique and velas.index.is_monotonic_increasing):
        raise ValueError(f"{nombre}: hay velas repetidas, en desorden o con valores vacíos")
    t = v.index
    sin_operar = np.asarray((t[1:] - t[:-1]) / HORA) - 1
    salto = supera(v['open'].to_numpy()[1:], SALTO_MAXIMO * v['close'].to_numpy()[:-1])
    cortes = np.flatnonzero((sin_operar >= HORAS_SIN_OPERAR) | salto) + 1

    monedas = []
    for k, (a, b) in enumerate(zip([0, *cortes], [*cortes, len(v)]), start=1):
        limite = t[b - 1] + HORAS_SIN_OPERAR * HORA
        if b < len(v) and t[b] <= limite:
            muere, motivo = t[b], 'salto'
        elif limite <= fin:
            muere, motivo = limite, 'sin operar'
        else:
            muere, motivo = None, ''
        monedas.append(Moneda(nombre if k == 1 else f'{nombre}.{k}',
                              _completar(v.iloc[a:b], fin if muere is None else muere), muere, motivo))
    return monedas


# =============================================================================
# LA LISTA DE CADA MES
# =============================================================================

@dataclass(frozen=True)
class Diario:
    """Lo que hace falta para elegir: una fila por día y una columna por moneda.

    Attributes:
        volumen: USDT operados en el día.
        operaciones: número de operaciones del día.
        cierre: último precio del día.
        primera: hora de la primera vela de cada moneda.
        muere: ver Moneda.muere (NaT si sigue viva).
    """
    volumen: pd.DataFrame
    operaciones: pd.DataFrame
    cierre: pd.DataFrame
    primera: pd.Series
    muere: pd.Series


def resumir_por_dia(monedas: Iterable[Moneda]) -> Diario:
    """Junta el resumen diario de todas las monedas. Recorre `monedas` una sola vez."""
    volumen, operaciones, cierre, primera, muere = {}, {}, {}, {}, {}
    for m in monedas:
        por_dia = m.velas.resample('1D')
        volumen[m.nombre] = por_dia['volumen_usdt'].sum()
        operaciones[m.nombre] = por_dia['n_trades'].sum()
        cierre[m.nombre] = por_dia['close'].last()
        primera[m.nombre] = m.velas.index[0]
        muere[m.nombre] = pd.NaT if m.muere is None else m.muere
    return Diario(pd.DataFrame(volumen), pd.DataFrame(operaciones), pd.DataFrame(cierre),
                  pd.Series(primera), pd.Series(muere, dtype='datetime64[ns]'))


def elegir_monedas(d: Diario, dia: pd.Timestamp, cuantas: int) -> pd.Series:
    """Las monedas con más volumen al empezar `dia`, usando solo los días anteriores.

    Returns:
        Volumen diario mediano, de mayor a menor, con el nombre como índice.
        Si dos empatan, van en orden alfabético.
    """
    ventana = slice(dia - DIAS_VOLUMEN * DIA, dia - DIA)
    ayer = dia - DIA
    volumen = d.volumen.loc[ventana]
    if len(volumen) < DIAS_VOLUMEN:
        raise ValueError(f"faltan días de historia para elegir las monedas del {dia.date()}")

    precios = d.cierre.loc[dia - (DIAS_VOLUMEN + 1) * DIA:ayer].to_numpy(float)
    with np.errstate(invalid='ignore'):
        cambios = np.abs(precios[1:] / precios[:-1] - 1)
    entra = ((d.primera <= dia - DIAS_EDAD * DIA).to_numpy()
             & (d.muere.isna() | (d.muere >= dia)).to_numpy()
             & (d.operaciones.loc[ayer].to_numpy() > 0)
             & np.array([n.split('.')[0] not in EXCLUIDAS for n in d.volumen.columns], dtype=bool))
    entra[entra] &= al_menos(np.median(cambios[:, entra], axis=0), CAMBIO_MINIMO)

    mediana = volumen.loc[:, entra].median().rename_axis('moneda').rename('volumen_mediano')
    return mediana.sort_index().sort_values(ascending=False, kind='stable').head(cuantas)


def listas_mensuales(d: Diario, meses: Iterable[pd.Timestamp], cuantas: int) -> pd.DataFrame:
    """Una fila por mes y puesto: mes, puesto (desde 1), moneda y volumen_mediano."""
    partes = []
    for mes in meses:
        elegidas = elegir_monedas(d, mes, cuantas).reset_index()
        elegidas.insert(0, 'puesto', np.arange(1, len(elegidas) + 1))
        elegidas.insert(0, 'mes', mes)
        partes.append(elegidas)
    return pd.concat(partes, ignore_index=True)


# =============================================================================
# GUARDAR Y LEER
# =============================================================================

_ESQUEMA = pa.schema([('timestamp', pa.timestamp('ns')), ('moneda', pa.string()),
                      *[(c, pa.float64()) for c in PRECIOS],
                      ('volumen_usdt', pa.float32()), ('compra_usdt', pa.float32()), ('n_trades', pa.int32())])


def guardar_monedas(monedas: Iterable[Moneda], carpeta: Path) -> list[Path]:
    """Guarda las velas en velas_01.parquet, velas_02.parquet… y las fichas en monedas.parquet.

    Cada moneda ocupa un bloque propio del archivo, para poder leerlas de a una
    sin cargar todo en memoria. Los precios conservan todos sus decimales.
    """
    rutas, fichas, escritor = [], [], None
    try:
        for m in monedas:
            if escritor is None or rutas[-1].stat().st_size > BYTES_POR_ARCHIVO:
                if escritor is not None:
                    escritor.close()
                rutas.append(carpeta / f'velas_{len(rutas) + 1:02d}.parquet')
                escritor = pq.ParquetWriter(
                    rutas[-1], _ESQUEMA, compression='zstd', compression_level=9, use_dictionary=['moneda', *PRECIOS],
                    column_encoding={'timestamp': 'DELTA_BINARY_PACKED', 'n_trades': 'DELTA_BINARY_PACKED',
                                     'volumen_usdt': 'BYTE_STREAM_SPLIT', 'compra_usdt': 'BYTE_STREAM_SPLIT'})
            tabla = pa.Table.from_pandas(m.velas.reset_index().assign(moneda=m.nombre), _ESQUEMA, preserve_index=False)
            escritor.write_table(tabla, row_group_size=len(tabla))
            fichas.append({'moneda': m.nombre, 'primera': m.velas.index[0], 'muere': m.muere, 'motivo': m.motivo,
                           'velas': len(tabla), 'archivo': rutas[-1].name})
    finally:
        if escritor is not None:
            escritor.close()
    pd.DataFrame(fichas).astype({'muere': 'datetime64[ns]'}).to_parquet(carpeta / 'monedas.parquet')
    return rutas


def leer_monedas(carpeta: Path) -> Iterator[Moneda]:
    """Lee de a una las monedas que guardó guardar_monedas()."""
    fichas = pd.read_parquet(carpeta / 'monedas.parquet')
    for archivo, grupo in fichas.groupby('archivo', sort=False):
        f = pq.ParquetFile(carpeta / archivo)
        for k, ficha in enumerate(grupo.itertuples()):
            v = f.read_row_group(k).to_pandas().set_index('timestamp').rename_axis('timestamp')
            if v['moneda'].iloc[0] != ficha.moneda or len(v) != ficha.velas:
                raise ValueError(f"{archivo} no coincide con monedas.parquet en {ficha.moneda}: vuelve a crearlos")
            v = v.drop(columns='moneda').astype({'n_trades': 'int64'})
            yield Moneda(ficha.moneda, v, None if pd.isna(ficha.muere) else ficha.muere, ficha.motivo)


def guardar_diario(d: Diario, carpeta: Path) -> None:
    """Guarda el resumen diario de TODAS las candidatas, para poder revisar las listas."""
    for nombre in ['volumen', 'operaciones', 'cierre']:
        getattr(d, nombre).to_parquet(carpeta / f'diario_{nombre}.parquet', compression='zstd')
    pd.DataFrame({'primera': d.primera, 'muere': d.muere}).to_parquet(carpeta / 'candidatas.parquet')


def leer_diario(carpeta: Path) -> Diario:
    """Lee lo que guardó guardar_diario()."""
    fichas = pd.read_parquet(carpeta / 'candidatas.parquet')
    return Diario(*(pd.read_parquet(carpeta / f'diario_{n}.parquet') for n in ['volumen', 'operaciones', 'cierre']),
                  fichas['primera'], fichas['muere'])
