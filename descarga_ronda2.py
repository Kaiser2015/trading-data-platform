"""
descarga_ronda2.py — Módulo 14: velas de todos los pares contra USDT.

Baja del archivo público de Binance las velas de 1 hora de octubre de 2019 a
noviembre de 2025, comprueba cada archivo con su CHECKSUM, y elige las monedas
de cada mes con las reglas de docs/HIPOTESIS_RONDA2.md (ver monedas.py).

No necesita cuenta ni claves: son datos públicos. No descarga ningún mes desde
diciembre de 2025, que es el examen final, y no prueba ninguna estrategia.

Uso:
    python descarga_ronda2.py

Son decenas de miles de archivos pequeños y puede tardar una hora o más. Si se
corta internet o cierras la ventana, vuelve a correrlo: sigue donde iba.

Mientras trabaja, guarda lo descargado en la carpeta temporal de Windows, para
que OneDrive no intente subirlo. Al final deja en datos/ronda2/ solo las
monedas que entraron alguna vez en la lista.

Si los números de una sola vela se contradicen, no deja nada en datos/ronda2/:
descartarla podría esconder un stop. Primero hay que decidir, por escrito, qué
hacer con ella. Todo lo guardado se revisa otra vez en cada corrida.
"""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import sys
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from data_engine import cargar_parquet
from descarga import (CARPETA_DATOS, COLUMNAS_BINANCE, INICIO_EXAMEN, INTENTOS, ArchivoCorruptoError,
                      DatosInvalidosError, _a_fecha, _leer_url, lista_meses)
from monedas import (ACTIVIDAD, EXCLUIDAS, GRANDES, HORA, PRECIOS, Moneda, guardar_diario, guardar_monedas,
                     listas_mensuales, operaciones_invalidas, resumir_por_dia, separar_monedas)
from registro import _huella_archivos

URL_LISTADO = 'https://s3-ap-northeast-1.amazonaws.com/data.binance.vision'
URL_ARCHIVOS = 'https://data.binance.vision'
PREFIJO = 'data/spot/monthly/klines/'

PRIMER_MES = '2019-10'                                              # octubre a diciembre de 2019: solo historia
PRIMERA_LISTA = '2020-01'
ULTIMO_MES = str((INICIO_EXAMEN - HORA).to_period('M'))             # noviembre de 2025
PUESTOS_GUARDADOS = 36                                              # la prueba 7 usa hasta 36 monedas
CODIGO_DATOS = ['descarga_ronda2.py', 'monedas.py', 'riesgo.py']    # si cambian, hay que volver a armar los datos
HILOS = 16

CARPETA_TEMPORAL = Path(tempfile.gettempdir()) / 'trading_ronda2'
_ALTO = threading.Event()                                           # avisa a todos los hilos que hay que parar


def _leer(url: str) -> bytes:
    """Como descarga._leer_url, y además reintenta si la respuesta llega cortada a la mitad.

    Con dos archivos por mes son unas 50.000 peticiones: alguna va a fallar.
    """
    for intento in range(1, INTENTOS + 1):
        try:
            return _leer_url(url)
        except FileNotFoundError:
            raise
        except (http.client.HTTPException, OSError) as e:
            error = e
        time.sleep(intento)
    raise ConnectionError(f"se perdió la conexión: {url} ({error})")


# =============================================================================
# 1. QUÉ HAY PUBLICADO
# =============================================================================

def listar(prefijo: str, url: str = URL_LISTADO) -> tuple[list[str], list[str]]:
    """Carpetas y archivos que Binance tiene bajo `prefijo`. Solo nombres, ningún precio."""
    carpetas, archivos, desde = [], [], ''
    while True:
        consulta = urllib.parse.urlencode({'delimiter': '/', 'prefix': prefijo, 'marker': desde})
        raiz = ET.fromstring(_leer(f'{url}?{consulta}'))
        campo = {e.tag.rpartition('}')[2]: e.text or '' for e in raiz}
        carpetas += [e.text for e in raiz.iterfind('{*}CommonPrefixes/{*}Prefix')]
        archivos += [e.text for e in raiz.iterfind('{*}Contents/{*}Key')]
        if campo.get('IsTruncated') != 'true':
            return carpetas, archivos
        if not campo.get('NextMarker') or campo['NextMarker'] == desde:
            raise DatosInvalidosError(f"el listado de {prefijo} quedó incompleto")
        desde = campo['NextMarker']


def pares_candidatos(url: str = URL_LISTADO) -> list[str]:
    """Todos los pares contra USDT, también los retirados, sin los 83 del anexo."""
    pares = [c.removeprefix(PREFIJO).rstrip('/') for c in listar(PREFIJO, url)[0]]
    return sorted(p for p in pares if p.endswith('USDT') and p.removesuffix('USDT') not in EXCLUIDAS | {''})


def meses_publicados(par: str, url: str = URL_LISTADO) -> list[str]:
    """Meses que Binance publica de un par, solo entre PRIMER_MES y ULTIMO_MES."""
    inicio, fin = f'{par}-1h-', '.zip'
    nombres = [a.rpartition('/')[2] for a in listar(f'{PREFIJO}{par}/1h/', url)[1]]
    meses = [n[len(inicio):-len(fin)] for n in nombres if n.startswith(inicio) and n.endswith(fin)]
    return sorted(m for m in meses if PRIMER_MES <= m <= ULTIMO_MES)


# =============================================================================
# 2. DESCARGA
# =============================================================================

def leer_velas(contenido: bytes) -> pd.DataFrame:
    """Convierte un .zip mensual ya verificado en velas con su volumen en USDT.

    Raises:
        DatosInvalidosError: si una hora o un número de operaciones no está
            escrito solo con cifras. Se mira el texto, porque al convertirlo a
            número 1.0000000000000001 ya es 1.
    """
    with zipfile.ZipFile(io.BytesIO(contenido)) as z, z.open(z.namelist()[0]) as f:
        crudo = pd.read_csv(f, header=None, names=COLUMNAS_BINANCE, dtype=str)
    if crudo['open_time'].iloc[0] == 'open_time':           # algunos archivos traen encabezado
        crudo = crudo.iloc[1:]
    for columna, que in [('open_time', 'hora'), ('n_trades', 'número de operaciones')]:
        if (malas := ~crudo[columna].str.fullmatch('[0-9]+', na=False)).any():
            raise DatosInvalidosError(f"{que} imposible: {crudo[columna][malas].iloc[0]!r}")
    v = pd.DataFrame({c: pd.to_numeric(crudo[c]) for c in PRECIOS}).assign(
        volumen_usdt=pd.to_numeric(crudo['quote_volume']), compra_usdt=pd.to_numeric(crudo['taker_buy_quote']),
        n_trades=pd.to_numeric(crudo['n_trades']).astype('int64'))
    return v.set_index(pd.DatetimeIndex(_a_fecha(crudo['open_time']), name='timestamp').as_unit('ns'))


def bajar_mes(par: str, mes: str, url: str = URL_ARCHIVOS) -> pd.DataFrame:
    """Baja un mes, lo verifica con su CHECKSUM y devuelve sus velas.

    Raises:
        ValueError: si se pide un mes del examen final.
        ArchivoCorruptoError: si el contenido no coincide con el CHECKSUM.
        DatosInvalidosError: si el archivo trae velas de otro mes.
    """
    if not PRIMER_MES <= mes <= ULTIMO_MES:
        raise ValueError(f"{mes} está fuera del diseño: desde {INICIO_EXAMEN.date()} todo queda bajo llave")
    direccion = f'{url}/{PREFIJO}' + urllib.parse.quote(f'{par}/1h/{par}-1h-{mes}.zip')
    esperado = _leer(direccion + '.CHECKSUM').split()[0].decode('ascii').lower()
    contenido = _leer(direccion)
    if hashlib.sha256(contenido).hexdigest() != esperado:
        raise ArchivoCorruptoError(f"{par} {mes}: el archivo no coincide con su CHECKSUM")
    v = leer_velas(contenido)
    if (v.index.to_period('M') != pd.Period(mes)).any():
        raise DatosInvalidosError(f"{par} {mes}: el archivo trae velas de otro mes")
    return v


REPETIDA = 'copia idéntica'


def revisar_velas(v: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Quita las copias idénticas de una vela y señala las que se contradicen.

    Lo único que se quita es una copia igual en todo, que no agrega ni borra
    información. Una vela que se contradice no se toca: con una sola,
    construir() se detiene.

    Una vela sin operaciones se reemplaza después por una hora plana (ver
    monedas.separar_monedas). Por eso debe ser plana de verdad: sin volumen, y al
    mismo precio del cierre anterior.

    Args:
        v: velas de un par, en orden.

    Returns:
        (velas sin copias, lo encontrado con su motivo: copias y problemas).
    """
    copias = v.reset_index().duplicated().to_numpy()
    encontradas, v = v[copias].assign(motivo=REPETIDA), v[~copias]
    ohlc, quieta, anterior = v[PRECIOS], v['n_trades'] == 0, v['close'].shift()
    motivos = {
        'dos versiones de la misma hora': v.index.duplicated(keep=False),
        'fuera de hora': v.index != v.index.floor('h'),
        'desordenada': np.diff(v.index.to_numpy('datetime64[ns]'), prepend=np.datetime64('1970-01-01')) < np.timedelta64(0),
        'valor vacío o infinito': ~np.isfinite(v.to_numpy(float)).all(axis=1),
        'número de operaciones imposible': operaciones_invalidas(v['n_trades']),
        'precio no positivo': (ohlc <= 0).any(axis=1),
        'máximo menor': v['high'] < ohlc.max(axis=1),
        'mínimo mayor': v['low'] > ohlc.min(axis=1),
        # Tolerancia relativa: Binance redondea por separado los dos volúmenes
        'volumen imposible': (v[ACTIVIDAD] < 0).any(axis=1) | (v['compra_usdt'] > v['volumen_usdt'] * (1 + 1e-6) + 1e-6),
        'volumen sin operaciones': quieta & (v[['volumen_usdt', 'compra_usdt']] > 0).any(axis=1),
        'operaciones sin volumen': ~quieta & (v['volumen_usdt'] <= 0),
        'precio que cambia sin operaciones': quieta & ((v['high'] != v['low']) | (anterior.notna() & (v['open'] != anterior))),
    }
    motivo = np.select([np.asarray(m) for m in motivos.values()], list(motivos), default='')
    return v, pd.concat([encontradas, v.assign(motivo=motivo)[motivo != '']])


def _ya_esta(par: str, carpeta: Path) -> bool:
    """Si el par ya se bajó completo. La primera versión del programa guardaba velas recortadas: esas se bajan otra vez."""
    recortadas = carpeta / f'{par}.rechazadas.csv'
    return (carpeta / f'{par}.parquet').exists() and not (recortadas.exists() and len(pd.read_csv(recortadas)))


def bajar_par(par: str, carpeta: Path, url_listado: str = URL_LISTADO, url_archivos: str = URL_ARCHIVOS) -> int:
    """Baja todos los meses de un par y los deja en `carpeta`. Si ya estaba, no hace nada.

    El archivo aparece con su nombre definitivo solo cuando está completo.

    Returns:
        Número de meses descargados en esta corrida.
    """
    ruta = carpeta / f'{par}.parquet'
    if _ya_esta(par, carpeta):
        return 0
    meses, partes = meses_publicados(par, url_listado), []
    for mes in meses:
        if _ALTO.is_set():
            raise InterruptedError(par)
        partes.append(bajar_mes(par, mes, url_archivos))
    if partes:                                              # cada fila trae su hora: el orden en que vengan no importa
        v = pd.concat(partes).sort_index(kind='stable')
    else:                                                   # el par es posterior a noviembre de 2025
        v = pd.DataFrame(columns=PRECIOS + ACTIVIDAD, index=pd.DatetimeIndex([], name='timestamp'), dtype=float)
    v, encontradas = revisar_velas(v)
    encontradas.to_csv(carpeta / f'{par}.revision.csv')
    parcial = ruta.with_suffix('.parcial')
    v.to_parquet(parcial, compression='zstd')
    parcial.replace(ruta)
    (carpeta / f'{par}.rechazadas.csv').unlink(missing_ok=True)
    return len(meses)


def bajar_todo(pares: list[str], carpeta: Path, url_listado: str = URL_LISTADO, url_archivos: str = URL_ARCHIVOS) -> int:
    """Baja muchos pares a la vez y muestra el avance. Devuelve los meses descargados.

    Raises:
        ConnectionError: si se pierde internet. Se detiene sin seguir con los demás.
        DatosInvalidosError: si algún archivo de Binance está mal. Primero
            termina los demás pares, y el mensaje dice cuáles faltan y por qué.
    """
    carpeta.mkdir(parents=True, exist_ok=True)
    meses, inicio, fallas = 0, time.perf_counter(), []
    _ALTO.clear()
    with ThreadPoolExecutor(HILOS) as grupo:
        tareas = {grupo.submit(bajar_par, p, carpeta, url_listado, url_archivos): p for p in pares}
        try:
            for listos, tarea in enumerate(as_completed(tareas), start=1):
                try:
                    meses += tarea.result()
                except ConnectionError:
                    raise
                except Exception as e:                          # un par dañado no debe perder el trabajo de los demás
                    fallas.append(f"{tareas[tarea]}: {type(e).__name__}: {e}")
                minutos = (time.perf_counter() - inicio) / 60
                faltan = minutos * (len(pares) - listos) / listos
                print(f"\r     {listos} de {len(pares)} pares, {meses} archivos nuevos. Van {minutos:.0f} min y faltan "
                      f"unos {faltan:.0f}   ", end='', flush=True)
        except BaseException:
            _ALTO.set()
            grupo.shutdown(wait=False, cancel_futures=True)
            raise
    print()
    if fallas:
        raise DatosInvalidosError(f"{len(fallas)} pares no se pudieron bajar:\n  " + "\n  ".join(sorted(fallas)))
    return meses


# =============================================================================
# 3. ARMAR LOS DATOS DE LA RONDA 2
# =============================================================================

def _monedas_de(pares: list[str], carpeta: Path, solo: set[str] | None = None) -> Iterator[Moneda]:
    """Las monedas de cada par ya descargado, de a una. `solo` limita los nombres."""
    for par in pares:
        for m in separar_monedas(par.removesuffix('USDT'), pd.read_parquet(carpeta / f'{par}.parquet'), INICIO_EXAMEN - HORA):
            if solo is None or m.nombre in solo:
                yield m


def version_datos() -> str:
    """Huella del código que arma datos/ronda2/. Queda junto a los datos, y validacion_ronda2 exige que coincida."""
    return _huella_archivos([Path(__file__).with_name(n) for n in CODIGO_DATOS])


def revisar_lo_guardado(pares: list[str], temporal: Path) -> None:
    """Revisa otra vez todas las velas guardadas, sin fiarse de los informes que dejó la descarga.

    Raises:
        DatosInvalidosError: si un archivo no se puede leer, o si alguna vela se
            contradice. También si quedó una copia: ya debía estar quitada.
    """
    problemas = []
    for par in pares:
        ruta = temporal / f'{par}.parquet'
        try:
            encontradas = revisar_velas(pd.read_parquet(ruta, columns=PRECIOS + ACTIVIDAD))[1]
        except (OSError, ValueError, TypeError, KeyError) as e:
            raise DatosInvalidosError(f"{par}: el archivo guardado está dañado. Bórralo y vuelve a correr: {ruta}") from e
        problemas += [f"{par} {f.Index}: {f.motivo}" for f in encontradas.itertuples()]
    if problemas:
        raise DatosInvalidosError(f"hay {len(problemas)} velas que se contradicen:\n  " + "\n  ".join(problemas[:20]))


def huellas_de_archivos(carpeta: Path) -> dict[str, str]:
    """Huella de cada archivo que deja la descarga. Con ella, validacion_ronda2 nota si alguno cambió después."""
    return {r.name: hashlib.sha256(r.read_bytes()).hexdigest()[:12] for r in sorted(carpeta.iterdir()) if r.name != 'origen.json'}


def comparar_con_ronda1(destino: Path, temporal: Path) -> str:
    """Las velas de BTC y ETH deben ser idénticas a las que ya se usaron en la ronda 1.

    Raises:
        DatosInvalidosError: si no lo son.
    """
    ruta, columnas = destino / 'velas_1h_diseno.parquet', [*PRECIOS, 'n_trades']
    if not ruta.exists():
        return "no se pudo comparar: falta velas_1h_diseno.parquet"
    antes = cargar_parquet(ruta, ['ticker', *columnas])
    for t in GRANDES:
        viejas = antes.loc[antes['ticker'] == t, columnas].sort_index()
        nuevas = pd.read_parquet(temporal / f'{t}USDT.parquet', columns=columnas)
        nuevas = nuevas[nuevas.index >= pd.Timestamp(PRIMERA_LISTA)]
        horas = [x.index.to_numpy('datetime64[ns]') for x in (viejas, nuevas)]
        if not (np.array_equal(*horas) and np.array_equal(viejas.to_numpy(float), nuevas.to_numpy(float))):
            raise DatosInvalidosError(f"las velas de {t} no son las de la ronda 1")
    return "iguales"


def meses_sin_archivo(pares: list[str], temporal: Path) -> list[str]:
    """Meses que faltan en medio de la historia de un par: puede ser una pausa real o un hueco del archivo."""
    faltan = []
    for par in pares:
        meses = pd.read_parquet(temporal / f'{par}.parquet', columns=['close']).index.to_period('M').unique()
        if len(meses):
            faltan += [f'{par} {m}' for m in pd.period_range(meses.min(), meses.max(), freq='M').difference(meses)]
    return faltan


def construir(destino: Path = CARPETA_DATOS, temporal: Path = CARPETA_TEMPORAL,
              url_listado: str = URL_LISTADO, url_archivos: str = URL_ARCHIVOS) -> dict:
    """Baja todo, elige las monedas de cada mes y guarda. Es lo que ejecuta el programa.

    Raises:
        DatosInvalidosError: si falta algún par, si alguna vela se contradice o
            si BTC y ETH no son las de la ronda 1.

    Si algo falla, también por internet, no queda nada en datos/ronda2/ que se
    pueda validar, ni siquiera lo que dejó una corrida anterior.
    """
    carpeta = destino / 'ronda2'
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / 'origen.json').unlink(missing_ok=True)       # sin él, validacion_ronda2 no acepta los datos
    print("1/3  Buscando qué pares hay publicados")
    pares = pares_candidatos(url_listado)
    if any(f'{g}USDT' not in pares for g in GRANDES):
        raise DatosInvalidosError("el listado no trae BTC y ETH: algo cambió en el archivo de Binance")
    print(f"     {len(pares)} pares contra USDT\n2/3  Bajando y verificando las velas")
    nuevos = bajar_todo(pares, temporal, url_listado, url_archivos)
    for vieja in [*carpeta.glob('*.parquet'), *carpeta.glob('*.csv'), *carpeta.glob('*.json')]:
        vieja.unlink()                                      # nada de una corrida anterior debe quedar mezclado
    print("3/3  Revisando todas las velas y eligiendo las monedas de cada mes (unos minutos)")
    revisar_lo_guardado(pares, temporal)
    ronda1 = comparar_con_ronda1(destino, temporal)
    tablas = [pd.read_csv(r).assign(par=r.name.split('.')[0]) for r in sorted(temporal.glob('*.revision.csv'))]
    copias = pd.concat([t for t in tablas if len(t)] or [pd.DataFrame(columns=['par', 'timestamp', 'motivo'])])
    copias = copias[copias['motivo'] == REPETIDA]
    diario = resumir_por_dia(_monedas_de(pares, temporal))
    meses = [pd.Timestamp(m) for m in lista_meses(PRIMERA_LISTA, ULTIMO_MES)]
    listas = listas_mensuales(diario, meses, PUESTOS_GUARDADOS)
    usadas = set(listas['moneda']) | set(GRANDES)
    guardar_monedas(_monedas_de(pares, temporal, usadas), carpeta)
    guardar_diario(diario, carpeta)
    listas.to_csv(carpeta / 'listas.csv', index=False)
    copias.to_csv(carpeta / 'copias_quitadas.csv', index=False)
    informe = {'pares': len(pares), 'nuevos': nuevos, 'monedas': diario.volumen.shape[1], 'usadas': len(usadas),
               'muertas': int(diario.muere.notna().sum()), 'por_mes': listas.groupby('mes').size(),
               'copias': copias.groupby('par').size(), 'sin_archivo': meses_sin_archivo(pares, temporal),
               'ronda1': ronda1, 'ultima': INICIO_EXAMEN - HORA,
               'bytes': sum(r.stat().st_size for r in carpeta.iterdir())}
    # Lo último de todo: si algo de lo anterior falla, los datos quedan sin autorizar
    origen = {'codigo': version_datos(), 'pares': len(pares), 'archivos': huellas_de_archivos(carpeta)}
    (carpeta / 'origen.json').write_text(json.dumps(origen, indent=1), encoding='utf-8')
    return informe


def main() -> int:
    print("Descarga de la ronda 2: datos públicos, sin claves. No prueba ninguna estrategia.\n")
    try:
        r = construir()
    except (DatosInvalidosError, ConnectionError, FileNotFoundError, ET.ParseError) as e:
        print(f"\n\nSE DETUVO: {e}")
        print("Vuelve a correr `python descarga_ronda2.py`: sigue donde iba. Si se repite, pásale este mensaje a Claude.")
        return 1
    except KeyboardInterrupt:
        print("\n\nInterrumpido. Vuelve a correr `python descarga_ronda2.py` cuando quieras: sigue donde iba.")
        return 1
    print("\n" + "=" * 62)
    print("RESULTADO (copia este bloque completo y pásaselo a Claude)")
    print("=" * 62)
    print(f"pares revisados:             {r['pares']} (archivos nuevos: {r['nuevos']})")
    print(f"monedas distintas:           {r['monedas']}, de las que {r['muertas']} dejaron de operar")
    print(f"monedas elegidas alguna vez: {r['usadas']}")
    print(f"listas mensuales:            {len(r['por_mes'])}, con {r['por_mes'].min()} a {r['por_mes'].max()} monedas")
    print(f"última hora permitida:       {r['ultima']}")
    print(f"BTC y ETH contra la ronda 1: {r['ronda1']}")
    print("velas que se contradicen:    0")
    print(f"copias idénticas quitadas:   {r['copias'].sum()} {', '.join(r['copias'].index[:12])}")
    print(f"meses que faltan en medio:   {len(r['sin_archivo'])} {', '.join(r['sin_archivo'][:12])}")
    print(f"tamaño en datos/ronda2:      {r['bytes'] / 1e6:.0f} MB")
    print("=" * 62)
    print(f"\nLos archivos temporales quedaron en {CARPETA_TEMPORAL}. No los borres todavía.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
