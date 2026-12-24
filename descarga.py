"""
descarga.py — Módulo 7: velas reales de Binance, verificadas.

Baja las velas de 1 hora de BTC y ETH del archivo público de Binance
(https://data.binance.vision), comprueba cada archivo con su CHECKSUM, revisa
la calidad de los datos y los guarda en Parquet, en el mismo formato long que
produce data_engine.ticks_a_ohlcv().

No necesita cuenta ni claves: son datos públicos.

Guarda DOS archivos separados, para cumplir la regla del examen final:

    datos/velas_1h_diseno.parquet   para diseñar y probar estrategias
    datos/velas_1h_examen.parquet   bajo llave: se abre una sola vez, al final

Uso:
    python descarga.py

Si se corta internet, vuelve a correrlo: los archivos ya verificados no se
descargan otra vez.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from data_engine import cargar_parquet, guardar_parquet

URL_BASE = 'https://data.binance.vision/data/spot/monthly/klines'
SIMBOLOS = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT'}
INTERVALO = '1h'
PASO = pd.Timedelta(hours=1)

MES_INICIAL = '2020-01'
MES_FINAL = '2026-11'
INICIO_EXAMEN = pd.Timestamp('2025-12-01')   # desde aquí, los datos quedan bajo llave

CARPETA_DATOS = Path('datos')
INTENTOS = 4

# Orden de las columnas en los archivos de Binance (vienen sin encabezado)
COLUMNAS_BINANCE = [
    'open_time', 'open', 'high', 'low', 'close', 'volume', 'close_time',
    'quote_volume', 'n_trades', 'taker_buy_base', 'taker_buy_quote', 'ignorar',
]


class ArchivoCorruptoError(Exception):
    """El archivo descargado no coincide con el CHECKSUM publicado por Binance."""


class DatosInvalidosError(Exception):
    """Los datos tienen errores que no se pueden aceptar (duplicados, velas imposibles)."""


# =============================================================================
# 1. DESCARGA
# =============================================================================

def lista_meses(desde: str, hasta: str) -> list[str]:
    """Meses entre dos fechas 'AAAA-MM', ambas incluidas.

    >>> lista_meses('2020-11', '2021-01')
    ['2020-11', '2020-12', '2021-01']
    """
    meses = [str(m) for m in pd.period_range(desde, hasta, freq='M')]
    if not meses:
        raise ValueError(f"Rango vacío: {desde} es posterior a {hasta}")
    return meses


def _leer_url(url: str, espera_s: float = 2.0) -> bytes:
    """Descarga una URL. Reintenta si falla la conexión, pero no si el archivo no existe."""
    for intento in range(1, INTENTOS + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as respuesta:
                return respuesta.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise FileNotFoundError(f"Binance no tiene este archivo: {url}") from e
            error: Exception = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            error = e
        if intento < INTENTOS:
            time.sleep(espera_s * intento)      # 2 s, 4 s, 6 s
    raise ConnectionError(f"No se pudo descargar tras {INTENTOS} intentos: {url} ({error})")


def _sha256(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def descargar_mes(simbolo: str, mes: str, carpeta: Path, url_base: str = URL_BASE) -> tuple[Path, bool]:
    """Descarga un mes de velas y lo verifica contra su CHECKSUM.

    El .zip solo se guarda DESPUÉS de verificarlo, junto con su CHECKSUM, así
    que un archivo a medias nunca queda en disco con el nombre definitivo.

    Args:
        simbolo: par de Binance, por ejemplo 'BTCUSDT'.
        mes: 'AAAA-MM'.
        carpeta: dónde guardar los .zip.
        url_base: se cambia solo en los tests.

    Returns:
        (ruta del .zip, True si hubo que descargarlo o False si ya estaba).

    Raises:
        ArchivoCorruptoError: si el contenido no coincide con el CHECKSUM.
        FileNotFoundError: si Binance no publica ese mes.
    """
    nombre = f'{simbolo}-{INTERVALO}-{mes}.zip'
    ruta = carpeta / simbolo / nombre
    ruta_suma = ruta.with_name(nombre + '.CHECKSUM')

    if ruta.exists() and ruta_suma.exists():
        if _sha256(ruta.read_bytes()) == ruta_suma.read_text().split()[0].lower():
            return ruta, False

    url = f'{url_base}/{simbolo}/{INTERVALO}/{nombre}'
    suma = _leer_url(url + '.CHECKSUM').decode('ascii')
    contenido = _leer_url(url)
    esperado, obtenido = suma.split()[0].lower(), _sha256(contenido)
    if obtenido != esperado:
        raise ArchivoCorruptoError(f"{nombre}: se esperaba {esperado[:12]}…, llegó {obtenido[:12]}…")

    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(nombre + '.parcial')
    temporal.write_bytes(contenido)
    temporal.replace(ruta)
    ruta_suma.write_text(suma)
    return ruta, True


# =============================================================================
# 2. LECTURA: de .zip de Binance a formato long
# =============================================================================

def _a_fecha(tiempos: pd.Series) -> pd.Series:
    """Convierte los tiempos de Binance a fecha (UTC, sin zona).

    Hasta diciembre de 2024 vienen en milisegundos; desde el 1 de enero de
    2025, en microsegundos. Se distinguen por su tamaño, fila por fila: hoy un
    tiempo en ms tiene 13 dígitos y en µs tiene 16.
    """
    t = tiempos.astype('int64')
    en_us = np.where(t >= 10**14, t, t * 1000)
    return pd.Series(pd.to_datetime(en_us, unit='us'), index=tiempos.index)


def leer_zip(ruta: Path, ticker: str) -> pd.DataFrame:
    """Lee un .zip mensual de Binance y lo deja en el formato de la plataforma.

    El delta sale del volumen comprador que publica Binance, sin bajar ticks:
        vendedor = volume - comprador
        delta    = comprador - vendedor = 2 * comprador - volume

    Args:
        ruta: archivo .zip ya verificado.
        ticker: nombre corto del activo ('BTC').

    Returns:
        DataFrame con índice timestamp (inicio de la vela, UTC) y columnas
        ticker, open, high, low, close, volume, n_trades, delta.
    """
    with zipfile.ZipFile(ruta) as z:
        with z.open(z.namelist()[0]) as f:
            crudo = pd.read_csv(f, header=None, names=COLUMNAS_BINANCE, dtype=str)

    # Por si algún archivo trae encabezado: la primera celda no sería un número
    if not crudo['open_time'].iloc[0].isdigit():
        crudo = crudo.iloc[1:].reset_index(drop=True)

    num = {c: pd.to_numeric(crudo[c]) for c in
           ['open', 'high', 'low', 'close', 'volume', 'taker_buy_base', 'n_trades']}
    df = pd.DataFrame({
        'timestamp': _a_fecha(crudo['open_time']),
        'ticker': ticker,
        'open': num['open'], 'high': num['high'], 'low': num['low'], 'close': num['close'],
        'volume': num['volume'],
        'n_trades': num['n_trades'].astype('int64'),
        'delta': 2 * num['taker_buy_base'] - num['volume'],
    })
    return df.set_index('timestamp')


# =============================================================================
# 3. CALIDAD
# =============================================================================

def buscar_huecos(df: pd.DataFrame, inicio: pd.Timestamp, fin: pd.Timestamp) -> pd.DataFrame:
    """Lista los tramos sin velas de cada activo entre inicio (incluido) y fin (excluido).

    Los huecos NO se rellenan aquí: se reportan para decidir qué hacer con
    ellos. Suelen ser paradas de mantenimiento de Binance.

    Returns:
        DataFrame con ticker, desde, hasta (primera y última vela que faltan) y velas.
    """
    esperadas = pd.date_range(inicio, fin, freq=PASO, inclusive='left')
    filas = []
    for ticker, grupo in df.groupby('ticker', observed=True):
        faltan = esperadas.difference(grupo.index)
        if len(faltan) == 0:
            continue
        # Un hueco nuevo empieza cuando la vela que falta no sigue a la anterior
        bloque = (pd.Series(faltan).diff() != PASO).cumsum().to_numpy()
        for _, tramo in pd.Series(faltan).groupby(bloque):
            filas.append({'ticker': ticker, 'desde': tramo.iloc[0],
                          'hasta': tramo.iloc[-1], 'velas': len(tramo)})
    return pd.DataFrame(filas, columns=['ticker', 'desde', 'hasta', 'velas'])


def validar(df: pd.DataFrame) -> None:
    """Exige que los datos no tengan errores inaceptables.

    Raises:
        DatosInvalidosError: con la lista completa de problemas encontrados.
    """
    problemas = []

    def revisar(malas: pd.Series | np.ndarray, texto: str) -> None:
        n = int(np.sum(malas))
        if n:
            primera = df.index[np.asarray(malas)][0]
            problemas.append(f"{n} velas {texto} (la primera: {primera})")

    ohlc = df[['open', 'high', 'low', 'close']]
    claves = pd.MultiIndex.from_arrays([df['ticker'], df.index])
    revisar(claves.duplicated(), "duplicadas")
    revisar(df.isna().any(axis=1), "con celdas vacías")
    revisar((ohlc <= 0).any(axis=1), "con precio cero o negativo")
    revisar(df['high'] < ohlc.max(axis=1), "con un máximo menor que otro precio")
    revisar(df['low'] > ohlc.min(axis=1), "con un mínimo mayor que otro precio")
    revisar(df['volume'] < 0, "con volumen negativo")
    # Tolerancia relativa: el delta sale de una resta de decimales
    revisar(df['delta'].abs() > df['volume'] * (1 + 1e-9) + 1e-9, "con delta mayor que el volumen")
    revisar(df.index != df.index.floor(PASO), "que no empiezan en una hora exacta")

    if problemas:
        raise DatosInvalidosError("; ".join(problemas))


def separar_examen(df: pd.DataFrame,
                   inicio_examen: pd.Timestamp = INICIO_EXAMEN) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parte los datos en (diseño, examen). Ninguna vela queda en los dos."""
    es_examen = df.index >= inicio_examen
    return df[~es_examen], df[es_examen]


# =============================================================================
# 4. LECTURA PARA EL LABORATORIO
# =============================================================================

def completar_grilla(df: pd.DataFrame) -> pd.DataFrame:
    """Completa las horas que faltan con precio plano y sin actividad, por activo.

    Es la misma política de velas vacías de data_engine.ticks_a_ohlcv: precio
    en el último cierre y volume = n_trades = delta = 0. Así las ventanas
    móviles cuentan horas de verdad. Como n_trades queda en 0, el backtest sabe
    que en esas horas no se podía operar.
    """
    partes = []
    for ticker, g in df.groupby('ticker'):
        g = g.sort_index()
        g = g.reindex(pd.date_range(g.index[0], g.index[-1], freq=PASO, name=df.index.name))
        g['close'] = g['close'].ffill()
        for col in ['open', 'high', 'low']:
            g[col] = g[col].fillna(g['close'])
        for col in ['volume', 'delta', 'n_trades']:
            g[col] = g[col].fillna(0)
        partes.append(g.assign(ticker=ticker, n_trades=g['n_trades'].astype('int64')))
    return pd.concat(partes).reset_index().sort_values(['timestamp', 'ticker']).set_index('timestamp')


def cargar_velas_diseno(carpeta: Path = CARPETA_DATOS) -> pd.DataFrame:
    """Carga las velas de diseño, con la grilla completa.

    No existe una función equivalente para el examen final: se escribirá en la
    tarea 15, cuando haya que abrirlo.

    Raises:
        FileNotFoundError: si todavía no se ha corrido `python descarga.py`.
        DatosInvalidosError: si el archivo contiene velas del examen final.
    """
    df = completar_grilla(cargar_parquet(carpeta / 'velas_1h_diseno.parquet'))
    if df.index.max() >= INICIO_EXAMEN:
        raise DatosInvalidosError("el archivo de diseño contiene velas del examen final")
    return df


# =============================================================================
# 5. PROGRAMA
# =============================================================================

def construir(desde: str = MES_INICIAL, hasta: str = MES_FINAL,
              carpeta: Path = CARPETA_DATOS, url_base: str = URL_BASE) -> dict:
    """Descarga, verifica, revisa y guarda todo. Es lo que ejecuta `python descarga.py`.

    Returns:
        dict con 'diseno' y 'examen' (número de velas), 'huecos' (DataFrame),
        'meses' y 'descargados' (archivos nuevos en esta corrida).
    """
    meses = lista_meses(desde, hasta)
    partes, descargados = [], 0
    for ticker, simbolo in SIMBOLOS.items():
        print(f"\n{ticker}: {len(meses)} meses")
        for i, mes in enumerate(meses, start=1):
            ruta, nuevo = descargar_mes(simbolo, mes, carpeta / 'crudos', url_base)
            descargados += nuevo
            partes.append(leer_zip(ruta, ticker))
            print(f"\r  {i}/{len(meses)}  {mes}  verificado", end='', flush=True)
        print()

    df = pd.concat(partes).reset_index().sort_values(['timestamp', 'ticker']).set_index('timestamp')
    validar(df)

    inicio = pd.Timestamp(meses[0])
    fin = pd.Timestamp(meses[-1]) + pd.offsets.MonthBegin(1)
    huecos = buscar_huecos(df, inicio, fin)
    huecos.to_csv(carpeta / 'huecos.csv', index=False)

    diseno, examen = separar_examen(df)
    for parte, nombre in [(diseno, 'diseno'), (examen, 'examen')]:
        if len(parte):
            guardar_parquet(parte, carpeta / f'velas_1h_{nombre}.parquet')

    return {'diseno': len(diseno), 'examen': len(examen), 'huecos': huecos,
            'meses': len(meses), 'descargados': descargados}


def main() -> int:
    parser = argparse.ArgumentParser(description='Descarga velas de 1 hora de BTC y ETH.')
    parser.add_argument('--desde', default=MES_INICIAL, help='primer mes, AAAA-MM')
    parser.add_argument('--hasta', default=MES_FINAL, help='último mes, AAAA-MM')
    args = parser.parse_args()

    print("Descargando velas de Binance (datos públicos, sin claves)")
    try:
        r = construir(args.desde, args.hasta)
    except (ArchivoCorruptoError, DatosInvalidosError, ConnectionError, FileNotFoundError) as e:
        print(f"\n\nSE DETUVO: {e}")
        print("Vuelve a correr `python descarga.py`. Si se repite, copia este mensaje y pásaselo a Claude.")
        return 1

    huecos = r['huecos']
    print("\n" + "=" * 62)
    print("RESULTADO (copia este bloque completo y pásaselo a Claude)")
    print("=" * 62)
    print(f"meses por activo:     {r['meses']} (archivos nuevos: {r['descargados']})")
    print(f"velas para diseñar:   {r['diseno']:,}")
    print(f"velas bajo llave:     {r['examen']:,}")
    print("duplicados:           0")
    print("velas imposibles:     0")
    print(f"huecos:               {len(huecos)} tramos, {int(huecos['velas'].sum())} velas en total")
    if len(huecos):
        print(huecos.to_string(index=False))
    print("=" * 62)
    return 0


if __name__ == '__main__':
    sys.exit(main())
