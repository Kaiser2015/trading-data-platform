"""
tests_descarga.py — Verificación de descarga.py, sin usar internet.

Los tests fabrican archivos iguales a los de Binance en una carpeta temporal y
hacen que el módulo los "descargue" de ahí. Así se puede comprobar qué pasa
con archivos dañados, meses que faltan o velas imposibles.

Ejecutar:  python tests_descarga.py
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

import descarga
from descarga import (ArchivoCorruptoError, DatosInvalidosError, buscar_huecos, construir,
                      descargar_mes, leer_zip, lista_meses, separar_examen, validar)


# =============================================================================
# FÁBRICA DE ARCHIVOS FALSOS
# =============================================================================

def _filas(mes: str, quitar: tuple[int, ...] = ()) -> list[str]:
    """Velas de 1 hora de un mes completo, en el formato de texto de Binance.

    quitar: posiciones de velas que se omiten (para fabricar huecos).
    """
    inicio = pd.Timestamp(mes)
    horas = pd.date_range(inicio, inicio + pd.offsets.MonthBegin(1), freq='h', inclusive='left')
    factor = 1_000_000 if inicio >= pd.Timestamp('2025-01-01') else 1_000   # µs o ms
    filas = []
    for i, h in enumerate(horas):
        if i in quitar:
            continue
        t0 = int(h.timestamp()) * factor
        t1 = t0 + 3600 * factor - 1
        p = 100 + i % 7
        filas.append(f"{t0},{p}.0,{p + 2}.0,{p - 1}.0,{p + 1}.0,10.0,{t1},1000.0,5,7.0,700.0,0")
    return filas


def _publicar(raiz: Path, simbolo: str, mes: str, filas: list[str], suma_falsa: bool = False) -> None:
    """Escribe el .zip y su .CHECKSUM donde Binance los pondría."""
    nombre = f'{simbolo}-1h-{mes}'
    carpeta = raiz / simbolo / '1h'
    carpeta.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(nombre + '.csv', '\n'.join(filas) + '\n')
    contenido = buffer.getvalue()
    suma = '0' * 64 if suma_falsa else hashlib.sha256(contenido).hexdigest()
    (carpeta / f'{nombre}.zip').write_bytes(contenido)
    (carpeta / f'{nombre}.zip.CHECKSUM').write_text(f'{suma}  {nombre}.zip\n')


@contextlib.contextmanager
def _mundo():
    """Da (carpeta del Binance falso, su dirección, carpeta de destino) y limpia al salir."""
    with tempfile.TemporaryDirectory() as t:
        servidor, destino = Path(t).resolve() / 'binance', Path(t).resolve() / 'datos'
        servidor.mkdir()
        destino.mkdir()
        yield servidor, servidor.as_uri(), destino


def _velas(n: int = 5) -> pd.DataFrame:
    idx = pd.date_range('2024-01-01', periods=n, freq='h', name='timestamp')
    return pd.DataFrame({'ticker': 'BTC', 'open': 100.0, 'high': 102.0, 'low': 99.0, 'close': 101.0,
                         'volume': 10.0, 'n_trades': 5, 'delta': 4.0}, index=idx)


def _debe_fallar(error: type[Exception], funcion, *args) -> str:
    try:
        funcion(*args)
    except error as e:
        return str(e)
    raise AssertionError(f"debía lanzar {error.__name__} y no lo hizo")


# =============================================================================
# DESCARGA
# =============================================================================

def test_lista_meses():
    assert lista_meses('2020-11', '2021-02') == ['2020-11', '2020-12', '2021-01', '2021-02']
    assert len(lista_meses('2020-01', '2026-11')) == 83
    _debe_fallar(ValueError, lista_meses, '2021-01', '2020-01')


def test_archivo_danado_se_rechaza_y_no_queda_en_disco():
    with _mundo() as (servidor, url, destino):
        _publicar(servidor, 'BTCUSDT', '2024-01', _filas('2024-01'), suma_falsa=True)
        _debe_fallar(ArchivoCorruptoError, descargar_mes, 'BTCUSDT', '2024-01', destino, url)
        assert not list(destino.rglob('*.zip')), "quedó en disco un archivo sin verificar"


def test_no_descarga_dos_veces():
    with _mundo() as (servidor, url, destino):
        _publicar(servidor, 'BTCUSDT', '2024-01', _filas('2024-01'))
        assert descargar_mes('BTCUSDT', '2024-01', destino, url)[1] is True
        assert descargar_mes('BTCUSDT', '2024-01', destino, url)[1] is False


def test_repara_archivo_local_danado():
    with _mundo() as (servidor, url, destino):
        _publicar(servidor, 'BTCUSDT', '2024-01', _filas('2024-01'))
        ruta, _ = descargar_mes('BTCUSDT', '2024-01', destino, url)
        bueno = ruta.read_bytes()
        ruta.write_bytes(bueno[:100])                      # simula un disco lleno o un corte
        assert descargar_mes('BTCUSDT', '2024-01', destino, url)[1] is True
        assert ruta.read_bytes() == bueno


# =============================================================================
# LECTURA
# =============================================================================

def test_vela_a_mano():
    # comprador 7 de 10 -> vendedor 3 -> delta = 7 - 3 = 4
    with _mundo() as (servidor, url, destino):
        _publicar(servidor, 'BTCUSDT', '2024-01', _filas('2024-01'))
        v = leer_zip(descargar_mes('BTCUSDT', '2024-01', destino, url)[0], 'BTC').iloc[0]
        assert v.name == pd.Timestamp('2024-01-01 00:00')
        assert (v['open'], v['high'], v['low'], v['close']) == (100, 102, 99, 101)
        assert (v['volume'], v['n_trades'], v['delta']) == (10, 5, 4)


def test_delta_vendedor_es_negativo():
    # comprador 2 de 10 -> vendedor 8 -> delta = 2 - 8 = -6
    with _mundo() as (servidor, url, destino):
        filas = [f.replace(',7.0,700.0,', ',2.0,200.0,') for f in _filas('2024-01')]
        _publicar(servidor, 'BTCUSDT', '2024-01', filas)
        df = leer_zip(descargar_mes('BTCUSDT', '2024-01', destino, url)[0], 'BTC')
        assert (df['delta'] == -6).all()


def test_milisegundos_y_microsegundos_empalman():
    # Diciembre 2024 viene en ms y enero 2025 en µs: la hora siguiente debe ser la siguiente
    with _mundo() as (servidor, url, destino):
        for mes in ['2024-12', '2025-01']:
            _publicar(servidor, 'BTCUSDT', mes, _filas(mes))
        a, b = (leer_zip(descargar_mes('BTCUSDT', m, destino, url)[0], 'BTC') for m in ['2024-12', '2025-01'])
        assert a.index[-1] == pd.Timestamp('2024-12-31 23:00')
        assert b.index[0] == pd.Timestamp('2025-01-01 00:00')
        assert (np.diff(pd.concat([a, b]).index) == np.timedelta64(1, 'h')).all()


def test_acepta_encabezado():
    with _mundo() as (servidor, url, destino):
        filas = [','.join(descarga.COLUMNAS_BINANCE)] + _filas('2024-01')
        _publicar(servidor, 'BTCUSDT', '2024-01', filas)
        assert len(leer_zip(descargar_mes('BTCUSDT', '2024-01', destino, url)[0], 'BTC')) == 31 * 24


# =============================================================================
# CALIDAD
# =============================================================================

def test_validar_acepta_datos_buenos():
    validar(_velas())


def test_validar_detecta_cada_error():
    casos = {
        'máximo menor': ('high', 100.5),
        'mínimo mayor': ('low', 100.5),
        'cero o negativo': ('low', 0.0),
        'volumen negativo': ('volume', -1.0),
        'delta mayor': ('delta', -11.0),
        'celdas vacías': ('close', np.nan),
    }
    for texto, (columna, valor) in casos.items():
        malo = _velas()
        malo.iloc[2, malo.columns.get_loc(columna)] = valor
        mensaje = _debe_fallar(DatosInvalidosError, validar, malo)
        assert texto in mensaje, f"{columna}={valor}: el mensaje fue '{mensaje}'"


def test_validar_detecta_duplicados_solo_del_mismo_activo():
    _debe_fallar(DatosInvalidosError, validar, pd.concat([_velas(), _velas().iloc[[1]]]))
    validar(pd.concat([_velas(), _velas().assign(ticker='ETH')]))   # misma hora, otro activo: correcto


def test_huecos_a_mano():
    # Faltan las velas 3 y 4 (un tramo) y la 7 (otro tramo)
    df = _velas(10).drop(_velas(10).index[[3, 4, 7]])
    h = buscar_huecos(df, pd.Timestamp('2024-01-01'), pd.Timestamp('2024-01-01 10:00'))
    assert h['velas'].tolist() == [2, 1]
    assert h['desde'].tolist() == [pd.Timestamp('2024-01-01 03:00'), pd.Timestamp('2024-01-01 07:00')]


def test_huecos_en_los_bordes():
    h = buscar_huecos(_velas(10).iloc[2:-1], pd.Timestamp('2024-01-01'), pd.Timestamp('2024-01-01 10:00'))
    assert h['velas'].tolist() == [2, 1]


def test_examen_no_se_mezcla_con_diseno():
    df = _velas(48)
    corte = pd.Timestamp('2024-01-02')
    diseno, examen = separar_examen(df, corte)
    assert diseno.index.max() < corte <= examen.index.min()
    assert len(diseno) + len(examen) == len(df)


# =============================================================================
# DE PUNTA A PUNTA
# =============================================================================

def test_proceso_completo():
    from analytics import agregar_indicadores
    from data_engine import cargar_parquet
    from estrategia import backtest, generar_senales
    with _mundo() as (servidor, url, destino):
        for simbolo in descarga.SIMBOLOS.values():
            for mes in ['2025-11', '2025-12']:
                quitar = (5, 6) if (simbolo, mes) == ('ETHUSDT', '2025-11') else ()
                _publicar(servidor, simbolo, mes, _filas(mes, quitar))
        with contextlib.redirect_stdout(io.StringIO()):
            r = construir('2025-11', '2025-12', destino, url)
        assert (r['diseno'], r['examen']) == (30 * 24 * 2 - 2, 31 * 24 * 2)
        assert r['huecos'][['ticker', 'velas']].values.tolist() == [['ETH', 2]]

        diseno = cargar_parquet(destino / 'velas_1h_diseno.parquet')
        assert diseno.index.max() < descarga.INICIO_EXAMEN
        # Las velas reales deben entrar sin cambios a los módulos del Mes 1
        _, metricas = backtest(generar_senales(agregar_indicadores(diseno)))
        assert sorted(metricas.index) == ['BTC', 'ETH']


# =============================================================================
# RUNNER
# =============================================================================

def _correr_todos() -> int:
    tests = [(n, f) for n, f in globals().items() if n.startswith('test_') and callable(f)]
    fallos = 0
    for nombre, test in tests:
        t0 = time.perf_counter()
        try:
            test()
            print(f"  [OK]    {nombre}  ({time.perf_counter() - t0:.2f}s)")
        except AssertionError as e:
            fallos += 1
            print(f"  [FALLA] {nombre}\n            -> {e}")
        except Exception as e:
            fallos += 1
            print(f"  [ERROR] {nombre}\n            -> {type(e).__name__}: {e}")
    print(f"\n{len(tests) - fallos}/{len(tests)} tests pasan")
    return fallos


if __name__ == '__main__':
    sys.exit(1 if _correr_todos() else 0)
