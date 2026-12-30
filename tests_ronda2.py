"""
tests_ronda2.py — Verificación de la ronda 2: descarga, listas, motor y pruebas.

No usa internet ni datos reales. La descarga se prueba contra un Binance de
mentira que corre en este mismo computador. Como en tests_motor.py, el motor se
compara con una segunda versión escrita aparte (_cuenta_simple) sobre cientos
de mercados al azar.

Ejecutar:  python tests_ronda2.py
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import http.server
import io
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
from dataclasses import replace
from pathlib import Path
from statistics import NormalDist
from types import SimpleNamespace

import numpy as np
import pandas as pd

import cartera
import correr_ronda2
import descarga_ronda2 as descarga2
import ensayo_ronda2
import monedas
import registro
import validacion
import validacion_ronda2 as v2
from analytics import agregar_indicadores
from cartera import (ABIERTA, ANTERIOR, DETENIDA, INVALIDA, PARADA, PERDIDA, PESO_CERO, SENAL, SIN_ESPACIO, SIN_OPERAR, STOP,
                     CostosCartera, Mercado, RiesgoCartera, armar_mercado, backtest_cartera, conciliar_cartera,
                     correr_experimento_cartera, mes_de_cada_hora, senales_en_lista, simular, tabla_de_puestos)
from costos import Costos
from descarga import INICIO_EXAMEN, ArchivoCorruptoError, DatosInvalidosError, cargar_velas_diseno
from estrategia import backtest_realista
from estrategias import _atr_diario, tendencia
from monedas import (EXCLUIDAS, HORA, Moneda, al_menos, elegir_monedas, guardar_diario, guardar_monedas, leer_diario,
                     leer_monedas, listas_mensuales, resumir_por_dia, separar_monedas, supera)
from registro import contar_intentos, leer_registro
from riesgo import Riesgo, alcanza

GRATIS = CostosCartera(0, 0, 0)
REGLAS = Path(__file__).with_name('docs') / 'HIPOTESIS_RONDA2.md'


def _debe_fallar(error: type[Exception], funcion, *args, **kwargs) -> str:
    try:
        funcion(*args, **kwargs)
    except error as e:
        return str(e)
    raise AssertionError(f"debía lanzar {error.__name__} y no lo hizo")


# =============================================================================
# 1. QUÉ ES UNA MONEDA
# =============================================================================

def _crudas(precios, inicio: str = '2020-01-01', volumen: float = 100.0) -> pd.DataFrame:
    """Velas publicadas con ese cierre en cada hora. None: esa hora no se publicó."""
    idx = pd.date_range(inicio, periods=len(precios), freq='h', name='timestamp')
    v = pd.DataFrame({'close': np.array(precios, dtype=float)}, index=idx).dropna()
    return pd.DataFrame({'open': v['close'], 'high': v['close'], 'low': v['close'], 'close': v['close'],
                         'volumen_usdt': volumen, 'compra_usdt': volumen / 2, 'n_trades': 5})


def test_anexo_es_el_del_documento():
    texto = REGLAS.read_text(encoding='utf-8').partition('## Anexo')[2]
    atadas = re.search(r'\(29\):\*\* (.*?)\.\n', texto)[1].split(', ')
    pares = re.search(r'versiones UP y DOWN de (.*?);', texto)[1].replace(' y ', ', ').split(', ')
    toros = re.search(r'versiones BULL y BEAR de (.*?);', texto)[1].replace(' y ', ', ').split(', ')
    copias = re.search(r'\(4\):\*\* (.*?)\.', texto)[1].split(', ')
    esperadas = ({*atadas, *copias, 'BULL', 'BEAR'} | {p + s for p in pares for s in ('UP', 'DOWN')}
                 | {p + s for p in toros for s in ('BULL', 'BEAR')})
    assert EXCLUIDAS == esperadas and len(EXCLUIDAS) == 83, EXCLUIDAS ^ esperadas
    assert not {'JUP', 'SYRUP', 'BTC', 'ETH', 'S', 'USUAL'} & EXCLUIDAS


def test_72_horas_sin_operar_es_otra_moneda():
    fin = pd.Timestamp('2020-03-01')
    for horas, cuantas in [(71, 1), (72, 2), (73, 2)]:
        ms = separar_monedas('X', _crudas([1.0] * 10 + [None] * horas + [2.0] * 10), fin)
        assert len(ms) == cuantas, f"{horas} horas: {len(ms)} monedas"
    a, b = ms
    assert (a.nombre, b.nombre, a.motivo) == ('X', 'X.2', 'sin operar')
    assert a.muere == pd.Timestamp('2020-01-01 09:00') + 72 * HORA == a.velas.index[-1]
    assert b.velas.index[0] == pd.Timestamp('2020-01-01 09:00') + 74 * HORA
    assert (a.velas['close'] == 1).all() and a.velas['n_trades'].iloc[10:].sum() == 0


def test_horas_publicadas_sin_operaciones_cuentan_como_pausa():
    v = _crudas([1.0] * 200)
    v.loc[v.index[10:90], 'n_trades'] = 0
    assert [m.nombre for m in separar_monedas('X', v, pd.Timestamp('2020-03-01'))] == ['X', 'X.2']


def test_salto_de_precio_es_otra_moneda():
    fin = pd.Timestamp('2020-01-02')
    assert len(separar_monedas('X', _crudas([1.0] * 5 + [5.0] * 20), fin)) == 1          # justo por 5: la misma
    a, b = separar_monedas('X', _crudas([1.0] * 5 + [5.01] * 20), fin)
    assert a.muere == b.velas.index[0] == pd.Timestamp('2020-01-01 05:00') and a.motivo == 'salto'
    assert a.velas['close'].iloc[-1] == 1 and a.velas['n_trades'].iloc[-1] == 0
    # Con una pausa corta en medio también es otra, y la anterior muere al volver
    a, b = separar_monedas('X', _crudas([1.0] * 5 + [None] * 8 + [900.0] * 9), fin)
    assert a.muere == b.velas.index[0] == pd.Timestamp('2020-01-01 13:00')
    # Una subida enorme DENTRO de una vela no es un salto, y una caída tampoco
    v = _crudas([1.0] * 5 + [9.0] * 20)
    v.loc[v.index[5], 'open'] = 1.0
    assert len(separar_monedas('X', v, fin)) == 1
    assert len(separar_monedas('X', _crudas([9.0] * 5 + [1.0] * 20), fin)) == 1


def test_el_redondeo_no_convierte_una_igualdad_en_salto():
    # 0.57 * 5 le da a Python 2.8499999999999996, así que 2.85 parecía más de 5 veces 0.57 (auditoría, H01)
    fin = pd.Timestamp('2020-01-02')
    for antes, justo in [(0.57, 2.85), (0.09, 0.45), (1.13, 5.65), (1.38, 6.90), (0.00000712, 0.0000356)]:
        for precio, cuantas in [(justo, 1), (justo * 0.99999, 1), (justo * 1.00001, 2)]:
            ms = separar_monedas('X', _crudas([antes] * 5 + [precio] * 20), fin)
            assert len(ms) == cuantas, f"de {antes} a {precio}: {len(ms)} monedas"
    assert not supera(2.85, 0.57 * 5) and al_menos(0.57 * 5, 2.85) and supera(2.8501, 0.57 * 5)
    assert not supera(-0.05, 95 / 100 - 1) and not al_menos(0.0019999, 0.002) and al_menos(0.002, 0.002)
    # Si el límite es cero, el margen sale del tamaño de las cifras que se restaron (cuarta auditoría, B11)
    assert supera(1e-12, 0) and not supera(1e-12, 0, escala=20_000) and supera(0.001, 0, escala=20_000)
    assert not supera(100 + 1e-9, 100, escala=20_000) and supera(-1, -2, escala=20_000)
    # Una cifra indefinida ni supera ni alcanza un límite (segunda auditoría, B03)
    assert not any(f(a, b) for f in (supera, al_menos) for a, b in [(np.nan, 0.002), (0.002, np.nan), (np.nan, np.nan)])


def test_pausa_al_final_de_los_datos():
    v = _crudas([1.0] * 10)
    ultima = v.index[-1]
    assert separar_monedas('X', v, ultima + 71 * HORA)[0].muere is None
    assert separar_monedas('X', v, ultima + 71 * HORA)[0].velas.index[-1] == ultima + 71 * HORA
    assert separar_monedas('X', v, ultima + 72 * HORA)[0].muere == ultima + 72 * HORA
    assert separar_monedas('X', v.iloc[:0], ultima) == []


# =============================================================================
# 2. LA LISTA DE CADA MES
# =============================================================================

def _azarosa(nombre: str, dias: int = 100, inicio: str = '2020-01-01', volumen: float = 100.0, semilla: int = 0,
             movimiento: float = 0.01) -> list[Moneda]:
    g = np.random.default_rng([semilla, *nombre.encode()])
    precio = 100 * np.exp(np.cumsum(g.normal(0, movimiento, dias * 24)))
    v = _crudas(precio, inicio, volumen)
    fin = pd.Timestamp('2020-01-01') + 100 * 24 * HORA - HORA
    return separar_monedas(nombre, v[v.index <= fin], fin)


def _elegidas(monedas: list[Moneda], dia: str = '2020-04-01', cuantas: int = 30) -> list[str]:
    return elegir_monedas(resumir_por_dia(monedas), pd.Timestamp(dia), cuantas).index.tolist()


def test_lista_por_volumen_y_empates():
    ms = [*_azarosa('A', volumen=5), *_azarosa('B', volumen=9), *_azarosa('D', volumen=7), *_azarosa('C', volumen=7)]
    assert _elegidas(ms) == ['B', 'C', 'D', 'A']
    assert _elegidas(ms, cuantas=2) == ['B', 'C']


def test_lista_usa_la_mediana_y_no_el_promedio():
    ms = [*_azarosa('A', volumen=5), *_azarosa('B', volumen=9)]
    ms[0].velas.loc['2020-03-10':'2020-03-20', 'volumen_usdt'] = 1e9            # 11 días de locura de 30
    assert _elegidas(ms) == ['B', 'A']
    ms[0].velas.loc['2020-03-10':'2020-03-26', 'volumen_usdt'] = 1e9            # 17 de 30: ya es la mediana
    assert _elegidas(ms) == ['A', 'B']


def test_lista_exige_60_dias():
    # 1 de abril menos 60 días = 1 de febrero de 2020 a las 00:00
    justa = _azarosa('A', inicio='2020-02-01 00:00')
    tarde = _azarosa('B', inicio='2020-02-01 01:00')
    assert _elegidas([*justa, *tarde]) == ['A']


def test_lista_exige_operar_el_ultimo_dia_y_estar_viva():
    ms = [*_azarosa('A'), *_azarosa('B'), *_azarosa('C')]
    ms[1].velas.loc['2020-03-31', 'n_trades'] = 0
    # C cambia de fichas el último día: ese mismo día operó, pero ya es otra moneda
    v = ms.pop().velas.copy()
    v.loc['2020-03-31 12:00':, ['open', 'high', 'low', 'close']] *= 1000
    ms += separar_monedas('C', v, v.index[-1])
    assert [m.nombre for m in ms] == ['A', 'B', 'C', 'C.2']
    assert _elegidas(ms) == ['A']


def test_lista_excluye_atadas_previstas_y_no_previstas():
    ms = [*_azarosa('A'), *_azarosa('USDC'), *_azarosa('BTCUP'), *_azarosa('WBTC'), *_azarosa('NUEVA', movimiento=1e-5)]
    ms += [Moneda('USDC.2', m.velas, None) for m in _azarosa('Z')]          # si volviera con el mismo nombre, tampoco
    assert _elegidas(ms) == ['A']
    # Con 0,201 % de cambio diario entra y con 0,199 % no, suba o baje
    for cambio, entra in [(0.00201, True), (0.00199, False), (-0.00201, True), (-0.00199, False)]:
        precio = np.repeat(100 * (1 + cambio) ** np.arange(100), 24)
        assert (_elegidas(separar_monedas('B', _crudas(precio), pd.Timestamp('2020-04-09 23:00'))) == ['B']) == entra, cambio
    # Justo en el límite entra: la mitad de los días cambia 0,1 % y la otra mitad 0,3 %. La mediana es 0,2 %, y
    # el redondeo la dejaba en 0,1999999 % (auditoría, H03)
    cambios = np.where(np.arange(100) % 2, 0.001, 0.003)
    m = separar_monedas('B', _crudas(np.repeat(100 * np.cumprod(1 + cambios), 24)), pd.Timestamp('2020-04-09 23:00'))
    dias = m[0].velas['close'].iloc[23::24].to_numpy()
    medianas = [np.median(np.abs(dias[k - 30:k] / dias[k - 31:k - 1] - 1)) for k in range(61, 99)]
    assert min(medianas) < 0.002, "ninguna queda por debajo del límite por redondeo: el test no prueba nada"
    assert all(_elegidas(m, f'{m[0].velas.index[0] + pd.Timedelta(days=k):%Y-%m-%d}') == ['B'] for k in range(61, 99))


def test_lista_no_usa_el_futuro():
    # Volúmenes y precios al azar cada día: mirar un solo día de más cambiaría las cifras
    g, dias = np.random.default_rng(0), pd.date_range('2020-01-01', periods=100, freq='D')
    ms = [m for k, n in enumerate('ABCDEFGH') for m in _azarosa(n, semilla=k, movimiento=0.0006)]
    for m in ms:
        m.velas['volumen_usdt'] = np.repeat(g.lognormal(0, 1, 100), 24)
    cambian = 0
    for dia in dias[62:]:
        completa, hasta = elegir_monedas(resumir_por_dia(ms), dia, 5), dia - HORA
        cortadas = [x for m in ms for x in separar_monedas(m.nombre, m.velas[m.velas.index <= hasta], hasta)]
        pd.testing.assert_series_equal(completa, elegir_monedas(resumir_por_dia(cortadas), dia, 5))
        cambian += completa.index.tolist() != elegir_monedas(resumir_por_dia(ms), dia - 24 * HORA, 5).index.tolist()
    assert cambian > 5, "la lista casi no cambia de un día a otro: el test no prueba nada"
    # Y el último día permitido sí cuenta, hasta su última hora
    dia = pd.Timestamp('2020-04-01')
    antes = elegir_monedas(resumir_por_dia(ms), dia, 5)
    ms[0].velas.loc[dia - HORA, 'volumen_usdt'] = 1e9
    ms[0].velas.loc[dia - 16 * 24 * HORA:dia - 25 * HORA, 'volumen_usdt'] = 1e6
    assert elegir_monedas(resumir_por_dia(ms), dia, 5).index[0] == 'A' != antes.index[0]


def test_guardar_y_leer_no_cambia_nada():
    ms = [*_azarosa('A'), *separar_monedas('B', _crudas([1.0] * 10 + [None] * 80 + [0.00000712] * 50), pd.Timestamp('2020-04-09 23:00'))]
    original = monedas.BYTES_POR_ARCHIVO
    with tempfile.TemporaryDirectory() as t:
        try:
            monedas.BYTES_POR_ARCHIVO = 1                   # un archivo por moneda
            assert len(guardar_monedas(ms, Path(t))) == len(ms) == 3
        finally:
            monedas.BYTES_POR_ARCHIVO = original
        for m, n in zip(ms, leer_monedas(Path(t)), strict=True):
            assert (m.nombre, m.muere, m.motivo) == (n.nombre, n.muere, n.motivo)
            for c in ['open', 'high', 'low', 'close', 'n_trades']:
                assert np.array_equal(m.velas[c].to_numpy(), n.velas[c].to_numpy()), c
            assert (m.velas.index == n.velas.index).all()
        assert len(guardar_monedas(ms, Path(t))) == 1 and [n.nombre for n in leer_monedas(Path(t))] == ['A', 'B', 'B.2']
        d = resumir_por_dia(ms)
        guardar_diario(d, Path(t))
        dia = pd.Timestamp('2020-04-01')
        pd.testing.assert_series_equal(elegir_monedas(d, dia, 5), elegir_monedas(leer_diario(Path(t)), dia, 5))


# =============================================================================
# 3. LA DESCARGA, CONTRA UN BINANCE DE MENTIRA
# =============================================================================

class _Binance(http.server.BaseHTTPRequestHandler):
    """Sirve el listado (de a 3 nombres por página) y los archivos, como el de verdad."""
    archivos: dict[str, bytes] = {}
    pedidos: list[str] = []
    cortar: set[str] = set()                # la primera vez que se piden, la respuesta llega a la mitad

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        ruta, _, consulta = self.path.partition('?')
        self.pedidos.append(urllib.parse.unquote(self.path))
        if consulta:
            return self._responder(self._listado(dict(urllib.parse.parse_qsl(consulta, keep_blank_values=True))))
        nombre = urllib.parse.unquote(ruta).lstrip('/')
        if nombre not in self.archivos:
            return self.send_error(404)
        contenido = self.archivos[nombre]
        if nombre in self.cortar:
            self.cortar.discard(nombre)
            self.send_response(200)
            self.send_header('Content-Length', str(len(contenido)))
            self.end_headers()
            self.wfile.write(contenido[:len(contenido) // 2])
            return None
        return self._responder(contenido)

    def _responder(self, contenido: bytes) -> None:
        self.send_response(200)
        self.send_header('Content-Length', str(len(contenido)))
        self.end_headers()
        self.wfile.write(contenido)

    def _listado(self, q: dict) -> bytes:
        nombres = sorted({q['prefix'] + n[len(q['prefix']):].partition('/')[0] + ('/' if '/' in n[len(q['prefix']):] else '')
                          for n in self.archivos if n.startswith(q['prefix'])})
        quedan = [n for n in nombres if n > q.get('marker', '')]
        pagina, sigue = quedan[:3], len(quedan) > 3
        partes = ''.join(f'<CommonPrefixes><Prefix>{n}</Prefix></CommonPrefixes>' if n.endswith('/')
                         else f'<Contents><Key>{n}</Key><Size>1</Size></Contents>' for n in pagina)
        marca = f'<NextMarker>{pagina[-1]}</NextMarker>' if sigue else ''
        return ('<?xml version="1.0" encoding="UTF-8"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f'<Name>data.binance.vision</Name>{marca}<IsTruncated>{str(sigue).lower()}</IsTruncated>{partes}'
                '</ListBucketResult>').encode('utf-8')


def _publicar(par: str, mes: str, semilla: int = 0, volumen: float = 1000.0, danado: bool = False,
              filas: list[str] | None = None) -> None:
    """Pone en el servidor un mes de velas de 1 hora y su CHECKSUM."""
    if filas is None:
        horas = pd.date_range(mes, pd.Timestamp(mes) + pd.offsets.MonthBegin(1), freq='h', inclusive='left')
        g = np.random.default_rng([semilla, int(mes[:4]), int(mes[5:])])
        cierre = np.round(100 * np.exp(np.cumsum(g.normal(0, 0.01, len(horas)))), 4)
        abre = np.r_[100.0, cierre[:-1]]
        factor = 10 ** 6 if mes >= '2025' else 10 ** 3
        filas = [f'{int(h.timestamp()) * factor},{a},{max(a, c)},{min(a, c)},{c},7.0,{int(h.timestamp()) * factor + 1},'
                 f'{volumen},5,3.0,{volumen * 0.4},0' for h, a, c in zip(horas, abre, cierre)]
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, 'w') as z:
        z.writestr(f'{par}-1h-{mes}.csv', '\n'.join(filas))
    nombre = f'{descarga2.PREFIJO}{par}/1h/{par}-1h-{mes}.zip'
    suma = hashlib.sha256(b'otra cosa' if danado else memoria.getvalue()).hexdigest()
    _Binance.archivos[nombre] = memoria.getvalue()
    _Binance.archivos[nombre + '.CHECKSUM'] = f'{suma}  {par}-1h-{mes}.zip\n'.encode()


@contextlib.contextmanager
def _binance():
    """Da la dirección del servidor. Las esperas entre intentos se saltan."""
    _Binance.archivos, _Binance.pedidos, _Binance.cortar = {}, [], set()
    servidor = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _Binance)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    dormir, antes = time.sleep, {k: os.environ.get(k) for k in ('no_proxy', 'NO_PROXY')}
    time.sleep = lambda _: None
    os.environ['no_proxy'] = os.environ['NO_PROXY'] = '127.0.0.1'
    try:
        yield f'http://127.0.0.1:{servidor.server_port}'
    finally:
        time.sleep = dormir
        for k, valor in antes.items():
            os.environ.pop(k, None) if valor is None else os.environ.__setitem__(k, valor)
        servidor.shutdown()
        servidor.server_close()


def _archivos_pedidos() -> list[str]:
    """Archivos que se bajaron. Los pedidos con '?' son listados, que solo traen nombres."""
    return [p for p in _Binance.pedidos if '?' not in p]


def test_listado_con_varias_paginas():
    with _binance() as url:
        pares = ['ADAUSDT', 'BTCUSDT', 'BTCUPUSDT', 'ETHBTC', 'ETHUSDT', 'SUSDT', 'USDCUSDT', 'WAVESUSDT', '币安人生USDT']
        for p in pares:
            _publicar(p, '2025-11')
        assert descarga2.pares_candidatos(url) == ['ADAUSDT', 'BTCUSDT', 'ETHUSDT', 'SUSDT', 'WAVESUSDT', '币安人生USDT']
        for mes in ['2019-08', '2019-09', '2019-10', '2024-06', '2025-10', '2025-12', '2026-01']:
            _publicar('ADAUSDT', mes)
        assert descarga2.meses_publicados('ADAUSDT', url) == ['2019-10', '2024-06', '2025-10', '2025-11']
        assert len(descarga2.bajar_mes('币安人生USDT', '2025-11', url)) == 720


def test_vela_en_usdt_a_mano():
    # Volumen en USDT 1000 (columna 8) y comprado en USDT 400 (columna 11), no los de la moneda
    with _binance() as url:
        _publicar('AUSDT', '2024-06')
        _publicar('AUSDT', '2025-06')                       # desde 2025 los tiempos vienen en microsegundos
        for mes in ['2024-06', '2025-06']:
            v = descarga2.bajar_mes('AUSDT', mes, url)
            assert v.index[0] == pd.Timestamp(mes) and v.index[-1] == pd.Timestamp(mes) + 719 * HORA
            assert v.iloc[0][['open', 'volumen_usdt', 'compra_usdt', 'n_trades']].tolist() == [100, 1000, 400, 5]


def test_el_examen_no_se_descarga():
    with _binance() as url, tempfile.TemporaryDirectory() as t:
        for mes in ['2025-10', '2025-11', '2025-12', '2026-01']:
            _publicar('AUSDT', mes)
        assert 'fuera del diseño' in _debe_fallar(ValueError, descarga2.bajar_mes, 'AUSDT', '2025-12', url)
        assert descarga2.bajar_par('AUSDT', Path(t), url, url) == 2
        archivos = _archivos_pedidos()
        assert len(archivos) == 4 and not [p for p in archivos if '2025-12' in p or '2026' in p]
        assert pd.read_parquet(Path(t) / 'AUSDT.parquet').index.max() == INICIO_EXAMEN - HORA


def test_velas_de_otro_mes_se_rechazan():
    # Si un archivo permitido trajera velas de diciembre de 2025, no debe entrar
    with _binance() as url:
        t = int(INICIO_EXAMEN.timestamp()) * 10 ** 6
        _publicar('AUSDT', '2025-11', filas=[f'{t},1,1,1,1,1,{t},1,1,1,1,0'])
        assert 'otro mes' in _debe_fallar(DatosInvalidosError, descarga2.bajar_mes, 'AUSDT', '2025-11', url)


def test_archivo_danado_no_detiene_a_los_demas():
    with _binance() as url, tempfile.TemporaryDirectory() as t:
        for p in ['AUSDT', 'BUSDT', 'CUSDT']:
            _publicar(p, '2025-11', danado=p == 'BUSDT')
        _debe_fallar(ArchivoCorruptoError, descarga2.bajar_mes, 'BUSDT', '2025-11', url)
        with contextlib.redirect_stdout(io.StringIO()):
            mensaje = _debe_fallar(DatosInvalidosError, descarga2.bajar_todo, ['AUSDT', 'BUSDT', 'CUSDT'], Path(t), url, url)
        assert '1 pares' in mensaje and 'BUSDT 2025-11' in mensaje
        assert sorted(r.name for r in Path(t).glob('*.parquet')) == ['AUSDT.parquet', 'CUSDT.parquet']


def test_sin_internet_se_detiene_enseguida():
    # Si se pierde la conexión, no debe intentar los otros cientos de pares
    original, llamadas = descarga2._leer_url, []

    def sin_red(url: str) -> bytes:
        llamadas.append(url)
        threading.Event().wait(0.01)                        # lo que tarda en fallar una petición
        raise ConnectionError("no hay red")
    with _binance() as url, tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
        try:
            descarga2._leer_url = sin_red
            mensaje = _debe_fallar(ConnectionError, descarga2.bajar_todo, [f'P{k}USDT' for k in range(300)], Path(t), url, url)
        finally:
            descarga2._leer_url = original
        assert 'conexión' in mensaje and len(set(llamadas)) < 100, f"insistió con {len(set(llamadas))} pares"
        # Y al volver, funciona
        _publicar('AUSDT', '2025-11')
        assert descarga2.bajar_todo(['AUSDT'], Path(t), url, url) == 1


def test_una_falla_de_red_frena_a_los_pares_en_curso():
    # Los pares que ya iban por la mitad también deben parar, y no quedar a medias en disco
    originales, bajados = (descarga2.bajar_mes, descarga2.meses_publicados), []

    def lento(par: str, mes: str, url: str) -> pd.DataFrame:
        threading.Event().wait(0.005)
        if par == 'MALO' and mes == '2020-05':
            raise ConnectionError("no hay red")
        bajados.append(mes)
        return _crudas([1.0] * 3, mes)
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
        try:
            descarga2.bajar_mes = lento
            descarga2.meses_publicados = lambda par, url: [str(m) for m in pd.period_range('2020-01', '2025-11', freq='M')]
            _debe_fallar(ConnectionError, descarga2.bajar_todo, ['MALO', *(f'P{k}USDT' for k in range(9))], Path(t))
        finally:
            descarga2.bajar_mes, descarga2.meses_publicados = originales
        assert len(bajados) < 300, f"bajó {len(bajados)} meses de 639 después de perder la conexión"
        assert not list(Path(t).glob('*.parquet'))


def test_respuesta_cortada_se_reintenta():
    with _binance() as url:
        _publicar('AUSDT', '2025-11')
        _Binance.cortar = {n for n in _Binance.archivos if n.endswith('.zip')}
        assert len(descarga2.bajar_mes('AUSDT', '2025-11', url)) == 720 and not _Binance.cortar


def test_velas_que_se_contradicen_se_senalan_y_no_se_borran():
    v = _crudas([10.0] * 11).astype({'n_trades': float})
    v.loc[v.index[1], 'high'] = 9.0
    v.loc[v.index[2], ['high', 'low', 'close']] = [12.0, 11.0, 12.0]
    v.loc[v.index[3], 'compra_usdt'] = 101.0
    v.loc[v.index[4], 'close'] = np.nan
    v.loc[v.index[5], ['low']] = 0.0
    v.loc[v.index[9], 'volumen_usdt'] = np.inf
    v.loc[v.index[10], ['volumen_usdt', 'compra_usdt']] = 0.0
    v = pd.concat([v, *(v.iloc[[0]].assign(n_trades=n).rename(index=lambda t: t + k * HORA)
                        for k, n in [(11, 0.5), (12, -1.0), (13, 5.5)])])
    otra = v.iloc[[6]].assign(low=8.0)                                           # dos versiones de la misma hora
    copia, corrida = v.iloc[[7, 7]], v.iloc[[8]].rename(index=lambda t: t + pd.Timedelta(minutes=5))
    todas = pd.concat([v, otra, copia, corrida]).sort_index(kind='stable')
    quedan, encontradas = descarga2.revisar_velas(todas)
    motivos = encontradas['motivo'].value_counts().to_dict()
    assert motivos == {'copia idéntica': 2, 'máximo menor': 1, 'mínimo mayor': 1, 'volumen imposible': 1,
                       'valor vacío o infinito': 2, 'precio no positivo': 1, 'dos versiones de la misma hora': 2,
                       'fuera de hora': 1, 'operaciones sin volumen': 1, 'número de operaciones imposible': 3}
    # Lo único que se quita son las dos copias: las velas con problemas siguen ahí
    assert len(quedan) == len(todas) - 2 and list(quedan.columns) == list(v.columns)
    assert 'desordenada' in set(descarga2.revisar_velas(_crudas([10.0] * 3).iloc[[0, 2, 1]])[1]['motivo'])


def test_una_vela_sin_operaciones_debe_ser_plana_de_verdad():
    # El motor la reemplaza por una hora plana, así que con volumen o con otro precio escondía un stop (R2-01)
    def motivos(**cambio) -> list[str]:
        v = _crudas([0.57] * 6).astype({'n_trades': float})
        v.loc[v.index[3], ['n_trades', 'volumen_usdt', 'compra_usdt']] = 0.0
        v.loc[v.index[3], list(cambio)] = list(cambio.values())
        return descarga2.revisar_velas(v)[1]['motivo'].tolist()
    assert motivos() == []
    assert motivos(low=0.50, volumen_usdt=100.0, compra_usdt=50.0) == ['volumen sin operaciones']
    assert motivos(volumen_usdt=1e-8) == ['volumen sin operaciones']
    assert motivos(low=0.50) == motivos(high=0.60) == ['precio que cambia sin operaciones']
    assert motivos(open=0.56, high=0.56, low=0.56, close=0.56) == ['precio que cambia sin operaciones']
    # La primera vela de un par no tiene un cierre anterior con el cual compararla
    v = _crudas([0.57] * 3)
    v.iloc[0, 4:] = 0
    assert descarga2.revisar_velas(v)[1].empty


def test_numero_de_operaciones_imposible():
    # Pasarlo a entero convertía 0,5 operaciones en cero (R2-01)
    def leer(operaciones: str = '5', hora: str = '1761955200000000', antes: str = '') -> pd.DataFrame:
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, 'w') as z:
            z.writestr('x.csv', f'{antes}{hora},1,1,1,1,7.0,1761955200000001,5,{operaciones},3.0,1,0\n'
                                '1761958800000000,1,1,1,1,7.0,1761958800000001,5,9,3.0,1,0')
        return descarga2.leer_velas(memoria.getvalue())
    assert leer('5')['n_trades'].tolist() == [5, 9] and leer('0')['n_trades'].tolist() == [0, 9]
    # Los dos últimos ya son 1 al convertirlos a número: hay que mirar el texto (cuarta auditoría, B08)
    for malo in ['0.5', '-1', 'inf', '', ' 5', '1.0000000000000001', '0.99999999999999999']:
        assert 'operaciones imposible' in _debe_fallar(DatosInvalidosError, leer, malo), malo
    # Un encabezado se salta. Una primera fila con la hora mal escrita no es un encabezado: antes se perdía (B07)
    encabezado = 'open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore\n'
    assert leer(antes=encabezado)['n_trades'].tolist() == [5, 9]
    for hora in [' 1761955200000000', '1761955200000000.0', '', 'x']:
        assert 'hora imposible' in _debe_fallar(DatosInvalidosError, leer, hora=hora), hora
    # Tampoco al armar las monedas, venga de donde venga la vela (R3-03)
    v = _crudas([1.0] * 4).astype({'n_trades': float})
    assert separar_monedas('A', v, v.index[-1])[0].velas['n_trades'].tolist() == [5] * 4
    for malo in [0.5, 5.5, -1.0, math.nan, math.inf]:
        v.iloc[2, v.columns.get_loc('n_trades')] = malo
        assert 'entero' in _debe_fallar(ValueError, separar_monedas, 'A', v, v.index[-1]), malo
    # Tampoco un hueco en el tipo de enteros que admite huecos: contaba como una hora sin operaciones (B09)
    for n in [pd.array([5, -1, 5, 5]), pd.array([5, None, 5, 5], dtype='Int64')]:
        assert 'entero' in _debe_fallar(ValueError, separar_monedas, 'A', v.assign(n_trades=n), v.index[-1])
    # Ni otro valor vacío, ni horas repetidas o en desorden: se rellenaban o se perdían sin avisar
    v = _crudas([1.0] * 4)
    for malas in [v.assign(low=[1, math.nan, 1, 1]), v.assign(volumen_usdt=[1, 1, math.inf, 1]), v.iloc[[0, 1, 1, 2]], v[::-1]]:
        assert 'repetidas, en desorden' in _debe_fallar(ValueError, separar_monedas, 'A', malas, v.index[-1])


def test_una_vela_que_se_contradice_detiene_la_descarga():
    # Convertirla en una hora sin operaciones podía esconder un stop (auditorías, H02 y R2-01)
    with _binance() as url, _periodo_corto(), tempfile.TemporaryDirectory() as t:
        for k, par in enumerate(['BTCUSDT', 'ETHUSDT', 'AUSDT']):
            for mes in [f'2025-{x:02d}' for x in range(7, 12)]:
                _publicar(par, mes, k, 1000.0 - k)
        destino, temporal, silencio = Path(t) / 'datos', Path(t) / 'temporal', io.StringIO()

        def construir() -> dict:
            with contextlib.redirect_stdout(silencio):
                return descarga2.construir(destino, temporal, url, url)

        def se_detiene(motivo: str) -> None:
            mensaje = _debe_fallar(DatosInvalidosError, construir)
            assert motivo in mensaje and 'AUSDT' in mensaje, mensaje
            assert not list((destino / 'ronda2').iterdir()), "dejó datos que se podrían validar"
        construir()
        assert (destino / 'ronda2' / 'origen.json').exists()
        filas = zipfile.ZipFile(io.BytesIO(_Binance.archivos[f'{descarga2.PREFIJO}AUSDT/1h/AUSDT-1h-2025-09.zip'])).read(
            'AUSDT-1h-2025-09.csv').decode().split('\n')
        campos = filas[5].split(',')
        for motivo, cambio in [('dos versiones de la misma hora', {3: str(float(campos[3]) / 2)}),
                               ('volumen imposible', {10: '99999'}), ('volumen sin operaciones', {8: '0'})]:
            mala = ','.join(cambio.get(k, x) for k, x in enumerate(campos))
            _publicar('AUSDT', '2025-09', filas=[*filas[:5], *([filas[5]] if 'versiones' in motivo else []), mala, *filas[6:]])
            (temporal / 'AUSDT.parquet').unlink()
            se_detiene(f'AUSDT 2025-09-01 05:00:00: {motivo}')
            # Sin el informe de la descarga, la vela guardada se vuelve a revisar igual (R2-03)
            (temporal / 'AUSDT.revision.csv').unlink()
            se_detiene(f'AUSDT 2025-09-01 05:00:00: {motivo}')
        # Un archivo guardado que no se puede leer, o al que se le coló una copia, tampoco pasa
        (temporal / 'AUSDT.parquet').write_bytes(b'roto')
        se_detiene('dañado')
        v = pd.read_parquet(temporal / 'ETHUSDT.parquet')
        v.astype({'close': str}).to_parquet(temporal / 'AUSDT.parquet')
        se_detiene('dañado')
        pd.concat([v, v.tail(1)]).to_parquet(temporal / 'AUSDT.parquet')
        se_detiene('copia idéntica')
        # Ni uno al que le cambiaron el número de operaciones por una fracción (tercera auditoría, R3-03)
        v.assign(n_trades=np.r_[v['n_trades'].to_numpy(float)[:-1], 0.5]).to_parquet(temporal / 'AUSDT.parquet')
        se_detiene('número de operaciones imposible')
        # Una copia idéntica en el archivo de Binance no es un problema: se quita, y se informa
        _publicar('AUSDT', '2025-09', filas=[*filas, *filas[:7]])
        (temporal / 'AUSDT.parquet').unlink()
        r = construir()
        assert r['copias'].to_dict() == {'AUSDT': 7} and (destino / 'ronda2' / 'origen.json').exists()


def test_una_descarga_que_falla_no_deja_autorizada_la_anterior():
    # Fallaba antes de borrar origen.json, y la validación aceptaba los datos de la corrida anterior (B04)
    with _binance() as url, _periodo_corto(), tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
        for k, par in enumerate(['BTCUSDT', 'ETHUSDT', 'AUSDT']):
            for mes in [f'2025-{x:02d}' for x in range(7, 12)]:
                _publicar(par, mes, k, 1000.0 - k)
        destino, temporal = Path(t) / 'datos', Path(t) / 'temporal'
        autoriza = destino / 'ronda2' / 'origen.json'
        descarga2.construir(destino, temporal, url, url)
        assert autoriza.exists()
        # Un archivo dañado en Binance
        _publicar('AUSDT', '2025-09', danado=True)
        (temporal / 'AUSDT.parquet').unlink()
        _debe_fallar(DatosInvalidosError, descarga2.construir, destino, temporal, url, url)
        assert not autoriza.exists()
        # O sin internet desde el principio
        _publicar('AUSDT', '2025-09', 2, 998.0)
        descarga2.construir(destino, temporal, url, url)
        assert autoriza.exists()
        original, descarga2.listar = descarga2.listar, lambda *a: (_ for _ in ()).throw(ConnectionError('no hay red'))
        try:
            _debe_fallar(ConnectionError, descarga2.construir, destino, temporal, url, url)
        finally:
            descarga2.listar = original
        assert not autoriza.exists()
        # O un fallo en lo último, al preparar el informe, con todos los datos ya guardados (cuarta auditoría, B10)
        original, descarga2.meses_sin_archivo = descarga2.meses_sin_archivo, lambda *a: (_ for _ in ()).throw(OSError('disco'))
        try:
            _debe_fallar(OSError, descarga2.construir, destino, temporal, url, url)
        finally:
            descarga2.meses_sin_archivo = original
        assert (destino / 'ronda2' / 'listas.csv').exists() and not autoriza.exists()


def test_el_orden_de_las_filas_de_un_archivo_no_importa():
    # Cada fila trae su hora, y al bajarlas se ordenan (B06)
    with _binance() as url, tempfile.TemporaryDirectory() as t:
        _publicar('AUSDT', '2025-11')
        descarga2.bajar_par('AUSDT', Path(t), url, url)
        nombre = f'{descarga2.PREFIJO}AUSDT/1h/AUSDT-1h-2025-11.zip'
        filas = zipfile.ZipFile(io.BytesIO(_Binance.archivos[nombre])).read('AUSDT-1h-2025-11.csv').decode().split('\n')
        bien = pd.read_parquet(Path(t) / 'AUSDT.parquet')
        _publicar('AUSDT', '2025-11', filas=filas[::-1])
        (Path(t) / 'AUSDT.parquet').unlink()
        assert descarga2.bajar_par('AUSDT', Path(t), url, url) == 1
        assert pd.read_parquet(Path(t) / 'AUSDT.parquet').equals(bien)


def test_baja_otra_vez_lo_que_recorto_la_primera_version():
    with _binance() as url, tempfile.TemporaryDirectory() as t:
        carpeta = Path(t)
        for par, malas in [('AUSDT', 0), ('BUSDT', 3)]:
            _publicar(par, '2025-11')
            _crudas([1.0] * 5).to_parquet(carpeta / f'{par}.parquet')
            _crudas([1.0] * malas).assign(motivo='duplicada').to_csv(carpeta / f'{par}.rechazadas.csv')
            assert descarga2.bajar_par(par, carpeta, url, url) == (1 if malas else 0)
        assert len(pd.read_parquet(carpeta / 'BUSDT.parquet')) == 720 and not (carpeta / 'BUSDT.rechazadas.csv').exists()
        assert descarga2.bajar_par('BUSDT', carpeta, url, url) == 0


@contextlib.contextmanager
def _periodo_corto():
    """Achica el período de la descarga a cinco meses, para probarla de punta a punta."""
    antes = descarga2.PRIMER_MES, descarga2.PRIMERA_LISTA
    descarga2.PRIMER_MES, descarga2.PRIMERA_LISTA = '2025-07', '2025-10'
    try:
        yield
    finally:
        descarga2.PRIMER_MES, descarga2.PRIMERA_LISTA = antes


def test_descarga_de_punta_a_punta():
    meses = [f'2025-{k:02d}' for k in range(7, 13)]
    with _binance() as url, _periodo_corto(), tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
        for k, par in enumerate(['BTCUSDT', 'ETHUSDT', 'AUSDT', 'USDCUSDT', 'BUSDT']):
            for mes in meses[4:] if par == 'BUSDT' else meses:       # B es muy nueva para entrar
                _publicar(par, mes, k, 1000.0 - k)
        _publicar('CUSDT', '2025-12')                                # solo existe en el examen
        destino, temporal = Path(t) / 'datos', Path(t) / 'temporal'
        r = descarga2.construir(destino, temporal, url, url)
        assert (r['pares'], r['nuevos'], r['monedas'], r['usadas']) == (5, 16, 4, 3)
        assert r['por_mes'].tolist() == [3, 3] and r['copias'].sum() == 0 and r['sin_archivo'] == []
        listas = pd.read_csv(destino / 'ronda2' / 'listas.csv')
        assert listas['moneda'].tolist() == ['BTC', 'ETH', 'A'] * 2 and listas['puesto'].tolist() == [1, 2, 3] * 2
        guardadas = list(leer_monedas(destino / 'ronda2'))
        assert [m.nombre for m in guardadas] == ['A', 'BTC', 'ETH']
        assert all(m.velas.index[-1] == INICIO_EXAMEN - HORA and m.muere is None for m in guardadas)
        assert _archivos_pedidos() and not [p for p in _archivos_pedidos() if '2025-12' in p], "pidió un mes del examen"
        # Junto a los datos queda la huella de cada archivo, para notar si alguno cambia después
        origen = json.loads((destino / 'ronda2' / 'origen.json').read_text(encoding='utf-8'))
        assert origen['archivos'] == descarga2.huellas_de_archivos(destino / 'ronda2')
        assert {'listas.csv', 'monedas.parquet', 'velas_01.parquet'} <= set(origen['archivos'])
        # Repetirla no baja nada, y retoma lo que falte
        assert descarga2.construir(destino, temporal, url, url)['nuevos'] == 0
        (temporal / 'AUSDT.parquet').unlink()
        assert descarga2.construir(destino, temporal, url, url)['nuevos'] == 5


def test_compara_con_la_ronda_1():
    with tempfile.TemporaryDirectory() as t:
        carpeta = Path(t)
        assert 'falta' in descarga2.comparar_con_ronda1(carpeta, carpeta)
        partes = []
        for k, par in enumerate(['BTC', 'ETH']):
            v = _crudas(100 + np.arange(50.0) + k, '2019-12-31')
            v.to_parquet(carpeta / f'{par}USDT.parquet')
            partes.append(v[v.index >= '2020-01-01'].assign(ticker=par))
        pd.concat(partes).to_parquet(carpeta / 'velas_1h_diseno.parquet')
        assert descarga2.comparar_con_ronda1(carpeta, carpeta) == 'iguales'
        v.iloc[-1, 0] += 1e-9
        v.to_parquet(carpeta / 'ETHUSDT.parquet')
        assert 'ETH' in _debe_fallar(DatosInvalidosError, descarga2.comparar_con_ronda1, carpeta, carpeta)


def test_meses_que_faltan_en_medio():
    with tempfile.TemporaryDirectory() as t:
        v = _crudas([1.0] * 24 * 100)
        v[v.index.month != 2].to_parquet(Path(t) / 'AUSDT.parquet')
        v.iloc[:0].to_parquet(Path(t) / 'BUSDT.parquet')
        assert descarga2.meses_sin_archivo(['AUSDT', 'BUSDT'], Path(t)) == ['AUSDT 2020-02']


# =============================================================================
# 4. EL MOTOR: CASOS A MANO
# =============================================================================

def _mercado(monedas: dict[str, list[tuple]], atr: float | np.ndarray = 5.0, muere: dict[str, int] | None = None) -> Mercado:
    """Velas a mano por moneda: (apertura, mínimo, cierre[, opera])."""
    tabla = np.array([[(*x, True) if len(x) == 3 else x for x in velas] for velas in monedas.values()], dtype=float)
    n = tabla.shape[1]
    nunca = np.iinfo(np.int64).max
    return Mercado(pd.date_range('2024-01-01', periods=n, freq='h'), list(monedas), *(tabla[:, :, k].copy() for k in range(3)),
                   tabla[:, :, 3] > 0, np.broadcast_to(np.asarray(atr, dtype=float), (len(monedas), n)).copy(),
                   np.array([(muere or {}).get(m, nunca) for m in monedas]), {}, ('a', 'b'))


def _senales(*filas: tuple[int, int, int]) -> pd.DataFrame:
    """Señales a mano: (moneda, enciende, apaga), en orden de llegada."""
    s = pd.DataFrame(filas, columns=['moneda', 'enciende', 'apaga'])
    return s.assign(puesto=s['moneda'])


def _plana(n: int, precio: float = 100.0) -> list[tuple]:
    return [(precio, precio, precio)] * n


SIN_TOPE = RiesgoCartera(por_operacion=0.01, total=1.0, caida_maxima=1.0)


def test_operacion_a_mano():
    # Se enciende al cierre de la vela 0: compra en la apertura de la 1, a 100.
    # Stop a 2 ATR = 90: arriesga 10 por unidad. 1 % de 20.000 = 200 -> 20 unidades.
    # Se apaga al cierre de la 2: vende en la apertura de la 3, a 110 -> +200.
    m = _mercado({'A': [(99, 98, 99), (100, 99, 105), (105, 104, 108), (110, 109, 111), (111, 111, 111)]})
    r = backtest_cartera(m, _senales((0, 0, 2)), GRATIS, SIN_TOPE)
    s = r.senales.iloc[0]
    assert (s['cantidad'], s['precio_compra'], s['stop'], s['precio_venta'], s['riesgo']) == (20, 100, 90, 110, 200)
    assert (s['compra'], s['venta'], s['final']) == (m.horas[1], m.horas[3], SENAL)
    assert r.curva['capital'].tolist() == [20_000, 20_100, 20_160, 20_200, 20_200]
    assert r.curva['invertido'].tolist() == [0, 2_100, 2_160, 0, 0]


def test_costos_distintos_por_moneda():
    # BTC paga 0,05 % de deslizamiento y A paga 0,10 %; los dos, 0,10 % de comisión
    c = CostosCartera()
    m = _mercado({'BTC': _plana(4), 'A': _plana(4)})
    r = backtest_cartera(m, _senales((0, 0, 2), (1, 0, 2)), c, SIN_TOPE).senales
    assert np.allclose(r['precio_compra'], [100.05, 100.1]) and np.allclose(r['precio_venta'], [99.95, 99.9])
    assert np.allclose(r['comision'], r['cantidad'] * (r['precio_compra'] + r['precio_venta']) * 0.001)
    caro = c.por(1.5)
    assert np.allclose([caro.comision, caro.deslizamiento_grandes, caro.deslizamiento_otras], [0.0015, 0.00075, 0.0015])


def test_perdida_en_el_stop_es_la_planeada():
    # Con costos, tocar el stop sin salto pierde exactamente 1 % / 30
    for nombre in ['BTC', 'A']:
        m = _mercado({nombre: [(100, 100, 100), (100, 100, 100), (100, 80, 95), (95, 95, 95)]})
        r = backtest_cartera(m, _senales((0, 0, 9)))
        assert math.isclose(r.senales['ganancia'].iloc[0], -20_000 * 0.01 / 30) and r.senales['final'].iloc[0] == STOP
        assert math.isclose(r.curva['capital'].iloc[-1], 20_000 - 20_000 * 0.01 / 30)


def test_stop_con_salto_y_al_minimo():
    # Abre en 85, por debajo del stop de 90: vende a 85. Con stops al mínimo, a 80
    m = _mercado({'A': [(100, 100, 100), (100, 95, 100), (85, 80, 82), (82, 82, 82)]})
    s = _senales((0, 0, 9))
    assert backtest_cartera(m, s, GRATIS, SIN_TOPE).senales['precio_venta'].iloc[0] == 85
    assert backtest_cartera(m, s, CostosCartera(0, 0, 0, prob_stop_al_minimo=1), SIN_TOPE).senales['precio_venta'].iloc[0] == 80
    # En la misma hora de la compra también salta, y no vuelve a comprar aunque siga encendida
    m = _mercado({'A': [(100, 100, 100), (100, 89, 100), (100, 100, 100), (100, 100, 100)]})
    r = backtest_cartera(m, s, GRATIS, SIN_TOPE)
    assert r.senales[['precio_venta', 'final']].iloc[0].tolist() == [90, STOP] and r.curva['invertido'].sum() == 0


def test_tope_reduce_por_igual():
    # Tres señales de 0,5 % con un tope de 1 %: cada una queda en un tercio de 1 %
    m = _mercado({'A': _plana(4), 'B': _plana(4, 50), 'C': _plana(4, 10)}, atr=np.array([[5.0], [2.0], [1.0]]))
    r = backtest_cartera(m, _senales((0, 0, 9), (1, 0, 9), (2, 0, 9)), GRATIS, RiesgoCartera(0.005, 0.01))
    assert np.allclose(r.senales['riesgo'], 200 / 3)
    assert np.allclose(r.senales['cantidad'], [200 / 3 / 10, 200 / 3 / 4, 200 / 3 / 2])


def test_tope_cuenta_lo_que_ya_esta_abierto():
    # A ocupa 150 de los 200 que se pueden arriesgar. B y C piden 150 cada una: les tocan 25
    m = _mercado({'A': _plana(6), 'B': _plana(6), 'C': _plana(6)})
    r = backtest_cartera(m, _senales((0, 0, 9), (1, 2, 9), (2, 2, 9)), GRATIS, RiesgoCartera(0.0075, 0.01))
    assert np.allclose(r.senales['riesgo'], [150, 25, 25])


def test_sin_espacio_la_senal_se_pierde():
    # A ocupa todo. B se enciende, no cabe, y no entra aunque A salga después y B siga encendida
    m = _mercado({'A': _plana(8), 'B': _plana(8)})
    r = backtest_cartera(m, _senales((0, 0, 4), (1, 2, 9)), GRATIS, RiesgoCartera(0.01, 0.01))
    assert r.senales['final'].tolist() == [SENAL, SIN_ESPACIO] and r.senales['cantidad'].tolist() == [20, 0]
    assert r.metricas.loc['CUENTA', 'senales_sin_espacio'] == 1


def test_primero_vende_y_despues_compra():
    # A sale en la misma apertura en que entra B: el espacio y el efectivo de A ya están libres
    m = _mercado({'A': _plana(8), 'B': _plana(8)}, atr=0.5)
    r = backtest_cartera(m, _senales((0, 0, 3), (1, 3, 9)), GRATIS, RiesgoCartera(0.01, 0.01))
    assert r.senales['final'].tolist() == [SENAL, ABIERTA] and np.allclose(r.senales['cantidad'], [200, 200])


def test_efectivo_corto_reduce_por_igual():
    # Con un ATR de 0,05 cada una pide 200.000 USDT. Entre las dos solo hay 20.000
    m = _mercado({'A': _plana(3), 'B': _plana(3)}, atr=np.array([[0.05], [0.10]]))
    r = backtest_cartera(m, _senales((0, 0, 9), (1, 0, 9)), CostosCartera(0.001, 0, 0), SIN_TOPE)
    gasto = r.senales['cantidad'] * r.senales['precio_compra'] * 1.001
    assert math.isclose(gasto.sum(), 20_000) and abs(r.curva['capital'].iloc[1] - r.curva['invertido'].iloc[1]) < 1e-6
    assert math.isclose(r.senales['riesgo'].iloc[0], r.senales['riesgo'].iloc[1])


def test_usa_el_capital_del_cierre_anterior_y_el_atr_anterior():
    # A pasa de 100 a 150 entre el cierre de la vela 2 y la apertura de la 3. B compra
    # en la 3 con el capital del cierre de la 2, y con el ATR conocido entonces
    atr = np.array([[5.0] * 6, [5.0, 5.0, 4.0, 1.0, 1.0, 1.0]])
    m = _mercado({'A': _plana(3) + _plana(3, 150), 'B': _plana(6)}, atr=atr)
    r = backtest_cartera(m, _senales((0, 0, 9), (1, 2, 9)), GRATIS, SIN_TOPE)
    assert r.senales['riesgo'].tolist() == [200, 200] and r.senales['stop'].tolist() == [90, 92]


def test_senal_que_ya_venia_encendida_no_compra():
    m = _mercado({'A': _plana(8)})
    s = _senales((0, 1, 9))
    for desde, final in [(0, ABIERTA), (1, ABIERTA), (2, ANTERIOR)]:
        r = backtest_cartera(m, s, GRATIS, SIN_TOPE, desde=desde)
        assert r.senales['final'].iloc[0] == final, desde
        assert len(r.curva) == 8 - desde and r.curva.index[0] == m.horas[desde]


def test_lo_anterior_a_la_cuenta_no_se_confunde_con_lo_rechazado():
    # Señales en las horas 0, 2 y 6, con una cuenta que empieza en la 5: solo hubo una oportunidad (auditoría, H10)
    m = _mercado({'A': _plana(12)})
    r = backtest_cartera(m, _senales((0, 0, 1), (0, 2, 3), (0, 6, 9)), GRATIS, SIN_TOPE, desde=5)
    assert r.senales['final'].tolist() == [ANTERIOR, ANTERIOR, SENAL]


def test_una_senal_sin_moneda_no_compra_la_ultima():
    # -1 es un puesto vacío, y para Python también es el último de la tabla (auditoría, H04)
    m = _mercado({'A': _plana(9), 'B': _plana(9)})
    for moneda in (-1, 2):
        assert 'sin moneda' in _debe_fallar(ValueError, simular, m, _senales((moneda, 0, 5)))


def test_espera_a_una_hora_con_operaciones():
    cerrado = (100, 100, 100, False)
    velas = [(100, 100, 100), cerrado, cerrado, (103, 103, 103), (104, 104, 104), cerrado, (106, 106, 106)]
    m = _mercado({'A': velas})
    r = backtest_cartera(m, _senales((0, 0, 4)), GRATIS, SIN_TOPE).senales.iloc[0]
    assert (r['compra'], r['precio_compra'], r['venta'], r['precio_venta']) == (m.horas[3], 103, m.horas[6], 106)
    # Si se apaga antes de poder comprar, se pierde
    assert backtest_cartera(m, _senales((0, 0, 2)), GRATIS, SIN_TOPE).senales['final'].iloc[0] == SIN_OPERAR


def test_stop_no_salta_sin_operaciones():
    m = _mercado({'A': [(100, 100, 100), (100, 100, 100), (100, 50, 100, False), (100, 100, 100)]})
    assert backtest_cartera(m, _senales((0, 0, 9)), GRATIS, SIN_TOPE).senales['final'].iloc[0] == ABIERTA


def test_compra_imposible_se_pierde():
    for atr in [math.nan, 0.0, 60.0]:                       # con 60, el stop quedaría en -20
        m = _mercado({'A': _plana(5)}, atr=np.array([[atr, 5, 5, 5, 5]]))
        assert backtest_cartera(m, _senales((0, 0, 9)), GRATIS, SIN_TOPE).senales['final'].iloc[0] == INVALIDA, atr
    # Un ATR menor que el deslizamiento deja el stop por encima del mercado
    m = _mercado({'A': _plana(5)}, atr=0.01)
    assert backtest_cartera(m, _senales((0, 0, 9)), CostosCartera(), SIN_TOPE).senales['final'].iloc[0] == INVALIDA


def test_moneda_que_deja_de_operar():
    # Última operación en la vela 3. Las velas 4 a 75 son las 72 horas; al cierre de la 75 vale cero.
    # La señal se apaga en la 10, pero no hay a quién venderle
    velas = _plana(3) + [(110, 110, 110)] + [(110, 110, 110, False)] * 80
    m = _mercado({'A': velas}, muere={'A': 75})
    r = backtest_cartera(m, _senales((0, 0, 10)), GRATIS, SIN_TOPE)
    assert (r.curva['capital'].iloc[3:75] == 20_200).all() and (r.curva['capital'].iloc[75:] == 18_000).all()
    s = r.senales.iloc[0]
    assert (s['final'], s['venta'], s['precio_venta'], s['ganancia']) == (PERDIDA, m.horas[75], 0, -2_000)
    assert conciliar_cartera(m, r)['coinciden']
    # Una señal nueva en una moneda muerta no compra
    assert backtest_cartera(m, _senales((0, 74, 90)), GRATIS, SIN_TOPE).senales['final'].iloc[0] == SIN_OPERAR


def test_lo_perdido_libera_el_riesgo():
    velas = _plana(3) + [(100, 100, 100, False)] * 9
    m = _mercado({'A': velas, 'B': _plana(12)}, muere={'A': 5})
    r = backtest_cartera(m, _senales((0, 0, 99), (1, 3, 99), (1, 5, 99)), GRATIS, RiesgoCartera(0.01, 0.01, caida_maxima=1))
    assert r.senales['final'].tolist() == [PERDIDA, SIN_ESPACIO, ABIERTA]


def test_parada_vende_todo_y_no_vuelve():
    # 80 % invertido: una caída de 20 % en A deja la cuenta 16 % abajo
    m = _mercado({'A': _plana(3) + _plana(6, 80), 'B': _plana(9)}, atr=np.array([[11.0], [5.0]]))
    r = backtest_cartera(m, _senales((0, 0, 99), (1, 1, 99), (1, 5, 99)), GRATIS, RiesgoCartera(0.176, 1.0))
    assert np.allclose(r.senales['cantidad'].iloc[:2], [160, 40]) and math.isclose(r.curva['capital'].iloc[3], 16_800)
    assert r.senales['final'].tolist() == [PARADA, PARADA, DETENIDA]
    assert r.metricas.loc['CUENTA', 'detenido_el'] == str(m.horas[3])
    assert (r.senales['venta'].iloc[:2] == m.horas[4]).all() and r.curva['invertido'].iloc[4:].sum() == 0


def test_dos_senales_en_la_misma_moneda_son_dos_posiciones():
    m = _mercado({'A': _plana(9)})
    r = backtest_cartera(m, _senales((0, 0, 3), (0, 1, 6)), GRATIS, SIN_TOPE)
    assert r.senales['cantidad'].tolist() == [20, 20] and r.curva['invertido'].tolist()[2:8] == [4_000, 4_000, 2_000, 2_000, 2_000, 0]


def test_el_peso_de_cada_senal():
    # El caso de test_operacion_a_mano: con peso 1 arriesga 200 USDT y compra 20 unidades. Con 2, el doble, y con 0,5, la mitad
    m = _mercado({'A': [(99, 98, 99), (100, 99, 105), (105, 104, 108), (110, 109, 111), (111, 111, 111)]})
    for peso, unidades in [(1, 20), (2, 40), (0.5, 10)]:
        r = backtest_cartera(m, _senales((0, 0, 2)).assign(peso=peso), GRATIS, SIN_TOPE)
        fila = r.senales.iloc[0]
        assert (fila['riesgo'], fila['cantidad'], fila['stop']) == (10 * unidades, unidades, 90)
        assert r.curva['capital'].iloc[-1] == 20_000 + 10 * unidades and conciliar_cartera(m, r)['coinciden']
    # Con cero no se compra, y las demás quedan como si no estuviera. Tampoco ocupa espacio en el tope
    s = _senales((0, 0, 2), (0, 0, 9), (0, 1, 9))
    r = backtest_cartera(m, s.assign(peso=[1.0, 0.0, 1.0]), GRATIS, RiesgoCartera(por_operacion=0.01, total=0.02))
    sin_ella = backtest_cartera(m, s.iloc[[0, 2]].reset_index(drop=True), GRATIS, RiesgoCartera(por_operacion=0.01, total=0.02))
    assert r.senales['final'].tolist() == [SENAL, PESO_CERO, ABIERTA] and r.curva.equals(sin_ella.curva)
    assert r.senales['riesgo'].tolist()[1] == 0 and r.senales.loc[1, ['compra', 'venta', 'ganancia']].isna().all()
    # El tope no cambia: dos señales con peso 2 piden 4 % y reciben 1 % cada una
    r = backtest_cartera(m, _senales((0, 0, 9), (0, 0, 9)).assign(peso=2.0), GRATIS, RiesgoCartera(por_operacion=0.01, total=0.02))
    assert np.allclose(r.senales['riesgo'], 200)
    # Una que venía encendida desde antes sigue siendo «anterior», aunque su peso sea cero
    r = backtest_cartera(m, _senales((0, 0, 9), (0, 1, 9)).assign(peso=0.0), desde=1)
    assert r.senales['final'].tolist() == [ANTERIOR, PESO_CERO]
    # Un peso indefinido no puede borrar su señal sin avisar
    for malo in (math.nan, math.inf, -0.1):
        assert 'peso' in _debe_fallar(ValueError, simular, m, _senales((0, 0, 2), (0, 1, 9)).assign(peso=[1.0, malo]))


def test_con_peso_uno_es_la_cuenta_de_siempre():
    for semilla in range(0, 300, 2):
        m, s, c, r = _azar(semilla)
        assert 'peso' not in s
        for a, b in zip(simular(m, s, c, r), simular(m, s.assign(peso=1.0), c, r), strict=True):
            assert np.array_equal(a, b, equal_nan=True), semilla


def test_un_peso_cero_no_cambia_la_suerte_de_las_demas():
    # Prueba 1: el sorteo de los stops al mínimo es de todas las señales, antes de quitar las que tienen nota cero
    m, s, _, _ = _azar(4, 600)
    sola, vistos = RiesgoCartera(por_operacion=1e-9, total=1.0, caida_maxima=1.0), 0
    for semilla in range(20):
        c = CostosCartera(prob_stop_al_minimo=0.5, semilla=semilla)
        todas = simular(m, s, c, sola)[9]                           # a qué precio se vendió cada una
        for k in range(len(s)):
            otras = simular(m, s.assign(peso=np.where(np.arange(len(s)) == k, 0.0, 1.0)), c, sola)[9]
            assert np.isnan(otras[k]) and np.array_equal(np.delete(otras, k), np.delete(todas, k), equal_nan=True)
        vistos += len({round(x, 9) for x in todas if x == x})
    assert vistos > 100


def test_entradas_invalidas():
    m = _mercado({'A': _plana(9)})
    _debe_fallar(ValueError, simular, m, _senales((0, 3, 5), (0, 1, 2)))
    for capital in [0, -1, math.nan]:
        _debe_fallar(ValueError, simular, m, _senales((0, 3, 5)), capital_inicial=capital)
    _debe_fallar(ValueError, RiesgoCartera, 0.02, 0.01)
    _debe_fallar(ValueError, CostosCartera, -0.1)


# =============================================================================
# 5. EL MOTOR: SEGUNDA VERSIÓN E INVARIANTES
# =============================================================================

def _azar(semilla: int, n: int = 300) -> tuple[Mercado, pd.DataFrame, CostosCartera, RiesgoCartera]:
    """Mercado pequeño con saltos, horas sin operaciones, monedas que mueren y señales por todas partes."""
    g = np.random.default_rng(semilla)
    k = int(g.integers(1, 6))
    cierre = 100 * np.exp(np.cumsum(g.normal(0, 0.02, (k, n)), axis=1))
    abre = np.c_[np.full(k, 100.0), cierre[:, :-1]] * np.exp(g.normal(0, 0.008, (k, n)))
    minimo = np.minimum(abre, cierre) * (1 - g.exponential(0.008, (k, n)))
    opera = g.random((k, n)) > 0.08
    muere = np.where(g.random(k) < 0.4, g.integers(20, n + 40, k), np.iinfo(np.int64).max)
    for j in range(k):
        opera[j, min(max(muere[j] - 15, 1), n):] = False            # deja de operar un poco antes de morir
        for i in range(1, n):
            if not opera[j, i]:
                abre[j, i] = minimo[j, i] = cierre[j, i] = cierre[j, i - 1]
    atr = np.abs(g.normal(3, 1, (k, n))) * g.choice([0.05, 1, 4])
    atr[:, :5] = np.nan
    m = Mercado(pd.date_range('2024-01-01', periods=n, freq='h'), [['BTC', 'A', 'ETH', 'B', 'C'][j] for j in range(k)],
                abre, minimo, cierre, opera, atr, muere, {}, ('a', 'b'))
    cuantas = int(g.integers(3, 40))
    otro = np.random.default_rng([semilla, 2])                      # aparte, para no cambiar el resto del caso
    enciende = np.sort(g.integers(0, n - 1, cuantas))
    s = pd.DataFrame({'moneda': g.integers(0, k, cuantas), 'enciende': enciende,
                      'apaga': np.minimum(enciende + g.integers(1, 60, cuantas), n), 'puesto': 0})
    total = float(g.choice([0.01, 0.05, 0.6]))
    al_minimo = float(g.choice([0, 0.5, 1]))
    riesgo = RiesgoCartera(total / int(g.integers(1, 6)), total, float(g.choice([1, 2])), float(g.choice([0.03, 0.15, 1])))
    # Costos distintos en cada caso. Con los normales no se notaba que la segunda versión los tenía escritos (V2-01)
    costos = CostosCartera(float(g.choice([0, 0.001, 0.0015])), float(g.choice([0, 0.0005, 0.00075])),
                           float(g.choice([0.001, 0.0015, 0.004])), al_minimo, semilla)
    if semilla % 2:                                                 # en la mitad de los casos, cada señal con su peso
        s['peso'] = np.where(otro.random(cuantas) < 0.15, 0.0, otro.uniform(0, 2, cuantas))
    return m, s, costos, riesgo


def _cuenta_simple(m: Mercado, s: pd.DataFrame, c: CostosCartera, r: RiesgoCartera, desde: int = 0) -> tuple[list, dict]:
    """Las reglas de la cuenta escritas desde el documento, sin mirar cartera.py. Lenta y directa."""
    dinero = pico = 20_000.0
    abiertas: dict[int, dict] = {}
    cerradas: dict[int, dict] = {}
    curva, apagada = [], False
    suerte = np.random.default_rng(c.semilla).random(len(s)) < c.prob_stop_al_minimo
    des = {j: c.deslizamiento_grandes if nombre in ('BTC', 'ETH') else c.deslizamiento_otras for j, nombre in enumerate(m.monedas)}
    veces = list(s['peso']) if 'peso' in s else [1] * len(s)         # cuántas veces lo normal arriesga cada una
    pendientes = {k: fila for k, fila in enumerate(s.itertuples(index=False)) if fila.enciende >= desde}
    for k in [k for k in pendientes if veces[k] == 0]:
        pendientes.pop(k)
        cerradas[k] = {'final': PESO_CERO}

    def salir(k: int, hora: int, precio: float, motivo: str) -> float:
        p = abiertas.pop(k)
        cerradas[k] = {**p, 'sale': hora, 'a': precio, 'final': motivo}
        return p['cuanto'] * precio * (1 - c.comision)

    for hora in range(desde, len(m.horas)):
        if hora > desde:
            for k in list(abiertas):
                j = abiertas[k]['moneda']
                if m.opera[j, hora] and (apagada or s['apaga'][k] <= hora - 1):
                    dinero += salir(k, hora, m.abre[j, hora] * (1 - des[j]), PARADA if apagada else SENAL)
            nuevas = {}
            for k, fila in list(pendientes.items()):
                if fila.enciende > hora - 1:
                    continue
                if apagada or fila.apaga <= hora - 1 or m.muere[fila.moneda] <= hora:
                    pendientes.pop(k)
                    cerradas[k] = {'final': DETENIDA if apagada else SIN_OPERAR}
                elif m.opera[fila.moneda, hora]:
                    pendientes.pop(k)
                    compra = m.abre[fila.moneda, hora] * (1 + des[fila.moneda])
                    atr = m.atr[fila.moneda, hora - 1]
                    limite = compra - r.multiplo_atr * atr
                    if not atr > 0 or limite <= 0 or limite >= m.abre[fila.moneda, hora] * (1 - 1e-9):
                        cerradas[k] = {'final': INVALIDA}
                        continue
                    pierde = compra * (1 + c.comision) - limite * (1 - des[fila.moneda]) * (1 - c.comision)
                    planea = veces[k] * r.por_operacion * curva[-1]
                    nuevas[k] = {'moneda': fila.moneda, 'entra': hora, 'de': compra, 'stop': limite,
                                 'arriesga': planea, 'cuanto': planea / pierde}
            if nuevas:
                libre = r.total * curva[-1] - sum(p['arriesga'] for p in abiertas.values())
                parte = min(1, libre / sum(p['arriesga'] for p in nuevas.values()),
                            dinero / sum(p['cuanto'] * p['de'] * (1 + c.comision) for p in nuevas.values()))
                for k, p in nuevas.items():
                    if parte <= 1e-9:
                        cerradas[k] = {'final': SIN_ESPACIO}
                        continue
                    p['cuanto'], p['arriesga'] = p['cuanto'] * parte, p['arriesga'] * parte
                    dinero -= p['cuanto'] * p['de'] * (1 + c.comision)
                    abiertas[k] = p
        for k in list(abiertas):
            p = abiertas[k]
            j = p['moneda']
            if m.opera[j, hora] and alcanza(m.minimo[j, hora], p['stop']):
                sale = m.minimo[j, hora] if suerte[k] else min(p['stop'], m.abre[j, hora])
                dinero += salir(k, hora, sale * (1 - des[j]), STOP)
            elif hora >= m.muere[j]:
                dinero += salir(k, hora, 0.0, PERDIDA)
        curva.append(dinero + sum(p['cuanto'] * m.cierra[p['moneda'], hora] for p in abiertas.values()))
        pico = max(pico, curva[-1])
        apagada = apagada or alcanza(curva[-1], pico * (1 - r.caida_maxima))
    return curva, {**cerradas, **{k: {**p, 'final': ABIERTA} for k, p in abiertas.items()}}


def test_segunda_version_coincide():
    vistos, quebradas = {}, 0
    for semilla in range(400):
        m, s, c, r = _azar(semilla)
        desde = [0, 0, 57][semilla % 3]
        a = backtest_cartera(m, s, c, r, desde=desde)
        curva, finales = _cuenta_simple(m, s, c, r, desde)
        assert np.allclose(a.curva['capital'], curva, rtol=1e-9), f"semilla {semilla}: capital distinto"
        if r.caida_maxima == 1 and 0 < min(curva) < 1e-6:           # lo perdió todo, y el redondeo decide si salta la parada
            quebradas += 1
            continue
        for k, fila in enumerate(a.senales.itertuples()):
            otra = finales.get(k, {'final': ANTERIOR if s['enciende'][k] < desde else SIN_OPERAR})
            vistos[fila.final] = vistos.get(fila.final, 0) + 1
            assert fila.final == otra['final'], f"semilla {semilla}, señal {k}: {fila.final} contra {otra['final']}"
            if 'cuanto' in otra:
                assert m.horas[otra['entra']] == fila.compra and np.allclose(
                    [otra['cuanto'], otra['de'], otra['stop'], otra['arriesga']],
                    [fila.cantidad, fila.precio_compra, fila.stop, fila.riesgo], rtol=1e-9), f"semilla {semilla}, señal {k}"
            if 'sale' in otra:
                assert m.horas[otra['sale']] == fila.venta and math.isclose(otra['a'], fila.precio_venta, abs_tol=1e-9)
    assert min(vistos.get(f, 0) for f in cartera.FINALES) >= 30, f"casi no hay casos de algún tipo: {vistos}"
    assert quebradas <= 3, f"{quebradas} casos sin comparar del todo"


def test_invariantes_de_la_cuenta():
    for semilla in range(200):
        m, s, c, r = _azar(semilla)
        x = backtest_cartera(m, s, c, r)
        assert (x.curva['capital'] - x.curva['invertido']).min() > -1e-6, f"semilla {semilla}: efectivo negativo"
        assert conciliar_cartera(m, x)['coinciden'], f"semilla {semilla}: {conciliar_cartera(m, x)}"
        compradas = x.senales[x.senales['compra'].notna()]
        for hora in compradas['compra'].unique():
            vivas = compradas[(compradas['compra'] <= hora) & ~(compradas['venta'] < hora)]
            # Lo que se vendió en esa misma apertura ya no ocupa riesgo; lo que saltó por stop en esa hora, sí
            vivas = vivas[~((vivas['venta'] == hora) & vivas['final'].isin([SENAL, PARADA]))]
            antes = x.curva['capital'].loc[hora - HORA]
            assert vivas['riesgo'].sum() <= r.total * antes * (1 + 1e-9), f"semilla {semilla}: pasó del tope en {hora}"


def test_el_futuro_no_cambia_el_pasado():
    for semilla in range(150):
        m, s, c, r = _azar(semilla)
        corte = int(np.random.default_rng(semilla).integers(30, len(m.horas) - 5))
        g = np.random.default_rng([semilla, 1])
        otros = {n: getattr(m, n).copy() for n in ('abre', 'minimo', 'cierra', 'atr')}
        for t in otros.values():
            t[:, corte:] *= g.uniform(0.3, 3, (len(m.monedas), 1))
        opera = m.opera.copy()
        opera[:, corte:] = g.random(opera[:, corte:].shape) > 0.5
        muere = np.where(m.muere >= corte, g.integers(corte, corte + 50, len(m.monedas)), m.muere)
        futuro = Mercado(m.horas, m.monedas, otros['abre'], otros['minimo'], otros['cierra'], opera, otros['atr'], muere, {}, ('', ''))
        s2 = s.assign(apaga=np.where(s['apaga'] >= corte, np.maximum(corte, s['enciende'] + 1), s['apaga']))
        s2 = s2.assign(moneda=np.where(s['enciende'] >= corte, 0, s['moneda']))
        if 'peso' in s:
            s2['peso'] = np.where(s['enciende'] >= corte, 1.5, s['peso'])
        a, b = simular(m, s, c, r)[0], simular(futuro, s2, c, r)[0]
        assert np.array_equal(a[:corte], b[:corte]), f"semilla {semilla}: cambió algo antes de la hora {corte}"
        assert np.array_equal(simular(m, s, c, r, hasta=corte)[0], a[:corte])


def test_compilado_y_sin_compilar_dan_lo_mismo():
    puro = getattr(cartera._recorrer, 'py_func', None)
    if puro is None:
        return                                              # sin numba solo existe una versión
    original = cartera._recorrer
    for semilla in range(60):
        m, s, c, r = _azar(semilla)
        a = simular(m, s, c, r)
        try:
            cartera._recorrer = puro
            b = simular(m, s, c, r)
        finally:
            cartera._recorrer = original
        assert all(np.array_equal(x, y, equal_nan=True) for x, y in zip(a, b, strict=True)), semilla
    g = np.random.default_rng(0)
    for _ in range(2_000):
        x = float(g.uniform(1, 100))
        y = x * (1 + float(g.choice([0, 5e-10, -5e-10, 2e-9, -2e-9, 0.1, -0.1])))
        assert cartera._alcanza(x, y) == alcanza(x, y)


# =============================================================================
# 6. DEL MERCADO A LAS SEÑALES
# =============================================================================

@functools.lru_cache(maxsize=None)
def _pequeno(semilla: int = 0, senal=tendencia, monedas: int = 8, deriva: float = 0.0) -> v2.Datos:
    """Catorce meses de un mercado inventado, de junio de 2022 a julio de 2023, con 5 variantes de la señal."""
    g = np.random.default_rng([semilla, 7])
    inicio, fin = pd.Timestamp('2022-06-01'), pd.Timestamp('2023-07-31 23:00')
    horas = pd.date_range(inicio - 62 * 24 * HORA, fin, freq='h', name='timestamp')
    comun, ms = g.normal(0, 0.006, len(horas)), []
    for k, nombre in enumerate(['BTC', 'ETH', *'ABCDEFGHIJ'][:monedas]):
        cambio = deriva + comun + g.normal(0, 0.006, len(horas))
        cierre = 100 * np.exp(np.cumsum(cambio))
        abre = np.r_[100, cierre[:-1]]
        v = pd.DataFrame({'open': abre, 'high': np.maximum(abre, cierre) * (1 + g.exponential(0.002, len(horas))),
                          'low': np.minimum(abre, cierre) * (1 - g.exponential(0.002, len(horas))), 'close': cierre,
                          'volumen_usdt': g.uniform(50, 100, len(horas)) * np.repeat(g.uniform(1, 2, len(horas) // 720 + 1), 720)[:len(horas)],
                          'compra_usdt': 1.0, 'n_trades': 5}, index=horas)
        if nombre == 'F':
            v = v[v.index < '2023-03-10']                   # una moneda que muere
        ms += separar_monedas(nombre, v, fin)
    meses = pd.date_range(inicio, fin, freq='MS')
    listas = listas_mensuales(resumir_por_dia(ms), meses, 6)
    variantes = {(v.entrada, v.salida) for v in [v2.PRINCIPAL, *v2.variantes_de_la_prueba_7()]}
    mercado = armar_mercado(ms, inicio, fin, sorted(variantes), senal)
    original = ensayo_ronda2.INICIO
    try:
        ensayo_ronda2.INICIO = inicio
        ronda1 = ensayo_ronda2._para_ronda1(ms)
    finally:
        ensayo_ronda2.INICIO = original
    return v2.Datos(mercado, tabla_de_puestos(mercado, listas), ronda1)


def test_el_mercado_usa_la_senal_de_la_ronda_1():
    # Las señales y el ATR deben ser los de estrategias.tendencia, con la historia anterior incluida
    fin = pd.Timestamp('2020-04-09 23:00')
    a, b = _azarosa('A', semilla=3)[0], _azarosa('B', semilla=4, inicio='2020-01-20')[0]
    inicio = pd.Timestamp('2020-02-01')
    m = armar_mercado([a, b], inicio, fin, [(48, 24), (480, 240)])
    for k, x in enumerate([a, b]):
        s = tendencia(x.velas.assign(ticker=x.nombre), 48, 24)
        esperada = s['senal'][s.index >= inicio].to_numpy()
        reconstruida = np.zeros(len(m.horas), dtype=int)
        for f in m.senales[(48, 24)].query('moneda == @k').itertuples():
            reconstruida[f.enciende:f.apaga] = 1
        ya_venia = s['senal'][s.index < inicio].iloc[-1] * int(np.argmin(np.r_[esperada, 0]))
        assert np.array_equal(reconstruida[ya_venia:], esperada[ya_venia:]) and reconstruida[:ya_venia].sum() == 0
        en_grilla = x.velas.reindex(m.horas)
        assert np.array_equal(m.abre[k], en_grilla['open'], equal_nan=True) and m.opera[k].all()
        assert np.array_equal(m.atr[k], pd.Series(_atr_diario(x.velas), x.velas.index).reindex(m.horas), equal_nan=True)
    assert len(m.senales[(48, 24)]) > 20 and len(m.senales[(480, 240)]) < len(m.senales[(48, 24)])


def test_el_mercado_antes_de_nacer_y_despues_de_morir():
    v = _crudas([7.0] * 30, '2020-02-02')
    x = separar_monedas('A', v, pd.Timestamp('2020-03-01'))[0]
    m = armar_mercado([x], pd.Timestamp('2020-02-01'), pd.Timestamp('2020-02-20'))
    assert np.isnan(m.cierra[0, :24]).all() and (m.cierra[0, 24:] == 7).all() and (m.abre[0, 24:] == 7).all()
    assert np.flatnonzero(m.opera[0]).tolist() == list(range(24, 54)) and m.muere[0] == 24 + 29 + 72
    _debe_fallar(ValueError, armar_mercado, [x], pd.Timestamp('2020-02-02'), pd.Timestamp('2020-02-20'))
    # Con una hora de menos, los precios quedarían corridos en la grilla
    for malas in [x.velas.drop(x.velas.index[5]), x.velas.iloc[::-1]]:
        assert 'faltan horas' in _debe_fallar(ValueError, armar_mercado, [Moneda('A', malas, None)],
                                              pd.Timestamp('2020-02-01'), pd.Timestamp('2020-02-20'))
    # Una moneda que murió antes de empezar no estorba
    m = armar_mercado([x], pd.Timestamp('2020-04-01'), pd.Timestamp('2020-04-05'))
    assert (m.cierra[0] == 7).all() and not m.opera.any() and m.muere[0] < 0 and len(m.senales[(480, 240)]) == 0


def test_la_senal_de_una_moneda_muerta_termina_con_ella():
    precio = np.r_[np.full(600, 10.0), np.linspace(11, 12, 50)]
    x = separar_monedas('A', _crudas(precio), pd.Timestamp('2020-03-31 23:00'))[0]
    s = armar_mercado([x], pd.Timestamp('2020-01-01'), pd.Timestamp('2020-03-31 23:00')).senales[(480, 240)]
    assert s[['enciende', 'apaga']].to_numpy().tolist() == [[600, 649 + 72]]
    # Si sigue viva y encendida al final, llega hasta la última hora
    x = separar_monedas('A', _crudas(precio), pd.Timestamp('2020-01-28 23:00'))[0]
    s = armar_mercado([x], pd.Timestamp('2020-01-01'), pd.Timestamp('2020-01-28 23:00')).senales[(480, 240)]
    assert s[['enciende', 'apaga']].to_numpy().tolist() == [[600, 28 * 24]]


def test_mercado_y_senales_no_usan_el_futuro():
    d = _pequeno()
    m = d.mercado
    corte = m.hora(pd.Timestamp('2023-03-12 05:00'))
    monedas = []
    for k, nombre in enumerate(m.monedas):
        velas = pd.DataFrame({'open': m.abre[k], 'low': m.minimo[k], 'close': m.cierra[k], 'high': np.maximum(m.abre[k], m.cierra[k]),
                              'volumen_usdt': 1.0, 'compra_usdt': 1.0, 'n_trades': m.opera[k] * 5}, index=m.horas.rename('timestamp'))
        monedas.append((nombre, velas))
    fin = m.horas[-1]
    completo = armar_mercado([x for n, v in monedas for x in separar_monedas(n, v, fin)], m.horas[0], fin, [(48, 24)])
    hasta = m.horas[corte - 1]
    corto = armar_mercado([x for n, v in monedas for x in separar_monedas(n, v[v.index <= hasta], hasta)], m.horas[0], hasta, [(48, 24)])
    for campo in ['abre', 'minimo', 'cierra', 'opera', 'atr']:
        assert np.array_equal(getattr(completo, campo)[:, :corte], getattr(corto, campo), equal_nan=campo != 'opera'), campo
    a, b = completo.senales[(48, 24)], corto.senales[(48, 24)]
    a = a[a['enciende'] < corte].reset_index(drop=True)
    pd.testing.assert_frame_equal(a.assign(apaga=a['apaga'].clip(upper=corte)), b.assign(apaga=b['apaga'].clip(upper=corte)))
    assert len(b) > 50


def test_con_una_moneda_repite_al_motor_de_la_ronda_1():
    # Una cuenta con una sola moneda y todo el riesgo para ella es justo lo que hacía backtest_realista
    vistos: set[str] = set()
    for semilla in range(24):
        nombre, minimo, caida = ['BTC', 'A'][semilla % 2], semilla % 3 == 0, [0.15, 0.03][semilla // 2 % 2]
        multiplo = [2.0, 0.6][semilla // 4 % 2]
        x = _azarosa(nombre, semilla=semilla)[0]
        x.velas['high'] = x.velas['close'] * 1.004
        x.velas['low'] = x.velas['close'] * 0.996
        x.velas['open'] = np.r_[100, x.velas['close'].iloc[:-1]].clip(x.velas['low'], x.velas['high'])
        x.velas.loc[x.velas.index[::37], 'n_trades'] = 0
        inicio, fin = x.velas.index[0], x.velas.index[-1]
        m = armar_mercado([x], inicio, fin, [(360, 60)])
        nuevo = backtest_cartera(m, m.senales[(360, 60)].assign(puesto=0), CostosCartera(prob_stop_al_minimo=minimo),
                                 RiesgoCartera(0.01, 0.01, multiplo, caida), 10_000)
        viejo = backtest_realista(tendencia(x.velas.assign(ticker=nombre), 360, 60), 10_000,
                                  Costos(0.001, 0.0005 if nombre == 'BTC' else 0.001, prob_stop_al_minimo=minimo),
                                  Riesgo(0.01, multiplo, caida))
        assert np.allclose(nuevo.curva['capital'], viejo.curva['capital'], rtol=1e-10), semilla
        hechas = nuevo.senales[nuevo.senales['compra'].notna()]
        assert len(hechas) == (viejo.ejecuciones['lado'] == 'compra').sum()
        vistos |= set(hechas['final'])
    assert vistos >= {SENAL, STOP, PARADA}, vistos


def test_senales_en_lista_a_mano():
    # Enero: A y B. Febrero: B y C. Febrero empieza en la hora 744
    horas = pd.date_range('2020-01-01', '2020-02-29 23:00', freq='h')
    vacio = np.zeros((3, len(horas)))
    s = pd.DataFrame([(0, 10, 900), (0, 743, 800), (0, 744, 800), (1, 743, 745), (1, 744, 750), (2, 700, 800), (2, 744, 1440)],
                     columns=['moneda', 'enciende', 'apaga'])
    m = Mercado(horas, ['A', 'B', 'C'], vacio, vacio, vacio, vacio > 0, vacio, np.zeros(3, int), {(1, 1): s}, ('', ''))
    listas = pd.DataFrame({'mes': pd.to_datetime(['2020-01-01'] * 2 + ['2020-02-01'] * 2), 'puesto': [1, 2, 1, 2],
                           'moneda': ['A', 'B', 'C', 'B']})
    puestos = tabla_de_puestos(m, listas)
    assert puestos.tolist() == [[0, 1], [2, 1]] and mes_de_cada_hora(horas)[[0, 743, 744]].tolist() == [0, 0, 1]
    esperadas = [[0, 10, 900, 0], [0, 743, 800, 0], [1, 743, 745, 1], [2, 744, 1440, 0], [1, 744, 750, 1]]
    assert senales_en_lista(m, (1, 1), puestos).to_numpy().tolist() == esperadas
    assert senales_en_lista(m, (1, 1), puestos[:, :1]).to_numpy().tolist() == [esperadas[k] for k in (0, 1, 3)]
    # Un mes con menos monedas deja un -1, que no es ninguna
    assert tabla_de_puestos(m, listas.iloc[:3]).tolist() == [[0, 1], [2, -1]]
    # Un mes sin ninguna no está en las reglas: se detiene (auditoría, H04)
    assert '2020-02' in _debe_fallar(ValueError, tabla_de_puestos, m, listas.iloc[:2])
    assert len(senales_en_lista(m, (1, 1), tabla_de_puestos(m, listas.iloc[:3]))) == 4


def test_salir_de_la_lista_no_obliga_a_vender():
    d = _pequeno()
    s = d.senales(v2.PRINCIPAL)
    r = backtest_cartera(d.mercado, s).senales
    r = r[r['venta'].notna() & r['compra'].notna()]
    lista = {(mes, d.mercado.monedas[k]) for mes, fila in enumerate(d.puestos) for k in fila}
    meses = pd.Series(mes_de_cada_hora(d.mercado.horas), d.mercado.horas)
    fuera = [(meses[f.venta], f.moneda) not in lista for f in r.itertuples()]
    assert sum(fuera) > 0, "ninguna posición salió de la lista: el test no prueba nada"
    assert all((meses[f.enciende], f.moneda) in lista for f in r.itertuples())


# =============================================================================
# 7. HERRAMIENTAS DE LAS OCHO PRUEBAS
# =============================================================================

def test_las_diez_variantes_son_las_aprobadas():
    vs = [v2.PRINCIPAL, v2.COMPARACION, *v2.variantes_de_la_prueba_7()]
    cifras = [(v.monedas, v.entrada, v.salida, v.multiplo_atr, round(v.riesgo.por_operacion * 100, 4), v.riesgo.total) for v in vs]
    assert cifras == [(30, 480, 240, 2, 0.0333, 0.01), ('BTC y ETH', 480, 240, 2, 0.5, 0.01),
                      (30, 384, 240, 2, 0.0333, 0.01), (30, 480, 192, 2, 0.0333, 0.01), (30, 480, 240, 1.6, 0.0333, 0.01),
                      (24, 480, 240, 2, 0.0417, 0.01), (30, 576, 240, 2, 0.0333, 0.01), (30, 480, 288, 2, 0.0333, 0.01),
                      (30, 480, 240, 2.4, 0.0333, 0.01), (36, 480, 240, 2, 0.0278, 0.01)]
    assert all(v.riesgo.caida_maxima == 0.15 for v in vs)
    assert (v2.INICIO, v2.FIN) == (pd.Timestamp('2020-01-01'), pd.Timestamp('2025-11-30 23:00'))
    assert (v2.REPETICIONES, v2.REMUESTREOS, v2.MESES_POR_BLOQUE, v2.HORAS_DE_BORDE) == (1000, 10000, 6, 2160)
    assert (v2.EXIGIDO, v2.EXIGIDO_AZAR, v2.RETENCION_MINIMA) == (0.95, 0.995, 0.70)
    assert (v2.UMBRAL_MES, v2.PERDIDA_MAXIMA_REGIMEN) == (0.05, 0.15)
    assert len(v2.PROPORCIONES) == 1001 and v2.PROPORCIONES[1] == 0.001 and v2.PROPORCIONES[-1] == 1
    assert v2.CORTE_TRAMOS == pd.Timestamp('2023-01-01') and cartera.CAPITAL_CARTERA == 20_000
    assert (descarga2.PRIMER_MES, descarga2.ULTIMO_MES, descarga2.PUESTOS_GUARDADOS) == ('2019-10', '2025-11', 36)


def test_cada_variante_usa_su_lista():
    vacio = np.zeros((40, 1))
    nombres = [f'M{k:02d}' for k in range(38)] + ['ETH', 'BTC']
    m = Mercado(pd.date_range('2020-01-01', periods=1), nombres, vacio, vacio, vacio, vacio > 0, vacio, vacio[:, 0], {}, ('', ''))
    d = v2.Datos(m, np.arange(72).reshape(2, 36) % 38, pd.DataFrame())
    columnas = {v.monedas: d.puestos_de(v) for v in [v2.PRINCIPAL, v2.COMPARACION, *v2.variantes_de_la_prueba_7()]}
    for cuantas in (24, 30, 36):
        assert np.array_equal(columnas[cuantas], d.puestos[:, :cuantas])
    assert columnas['BTC y ETH'].tolist() == [[39, 38], [39, 38]]


def test_mover_el_calendario_a_mano():
    # Dos meses de 10 horas. En el primero la lista es [5, 6] y en el segundo [7, 7]
    meses, puestos = np.repeat([0, 1], 10), np.array([[5, 6], [7, 7]])
    s = pd.DataFrame({'moneda': [5, 6, 7], 'enciende': [1, 1, 12], 'apaga': [4, 9, 20], 'puesto': [0, 1, 0]})
    a = v2.mover_calendario(s, puestos, meses, 3)
    assert a.to_numpy().tolist() == [[5, 4, 7, 0], [6, 4, 12, 1], [7, 15, 18, 0]]      # cruza el final: se apaga en la 18
    b = v2.mover_calendario(s, puestos, meses, 10)
    assert b.to_numpy().tolist() == [[5, 2, 10, 0], [7, 11, 14, 0], [7, 11, 18, 1]]    # da la vuelta; dos en la misma moneda
    # Si en la nueva fecha no existe el puesto, no se inventa una moneda (auditoría, H04)
    for vacio in ([7, -1], [-1, -1]):
        assert 'menos monedas' in _debe_fallar(ValueError, v2.mover_calendario, s, np.array([[5, 6], vacio]), meses, 10)


def test_lo_que_cruza_el_final_se_vende_con_costos():
    # Ocho horas a 100. La señal corrida se enciende en la 4 y duraría siete más (auditoría, H05)
    m = _mercado({'A': _plana(8)})
    s = _senales((0, 0, 7)).assign(puesto=0)
    r = backtest_cartera(m, v2.mover_calendario(s, np.array([[0]]), np.zeros(8, int), 4))
    x = r.senales.iloc[0]
    assert (x['compra'], x['venta'], x['final']) == (m.horas[5], m.horas[7], SENAL)
    assert round(r.curva['capital'].iloc[-1], 4) == 19_999.7406
    # Si en la última hora no hay mercado no se puede vender: queda abierta, y la validación las cuenta (B02)
    m.opera[0, -1] = False
    r = backtest_cartera(m, v2.mover_calendario(s, np.array([[0]]), np.zeros(8, int), 4))
    assert r.senales['final'].tolist() == [ABIERTA] and round(r.curva['capital'].iloc[-1], 4) == 19_999.8702
    assert v2.quedan_abiertas(simular(m, v2.mover_calendario(s, np.array([[0]]), np.zeros(8, int), 4))[4]) == 1
    m.opera[0, -1] = True
    # Si se enciende cuando ya no queda tiempo para vender, no compra
    for salto in (6, 7):
        assert backtest_cartera(m, v2.mover_calendario(s, np.array([[0]]), np.zeros(8, int), salto)).curva['invertido'].sum() == 0


def test_al_mover_el_calendario_cada_peso_sigue_con_su_senal():
    # Lo avisó ChatGPT para la prueba 3 de la ronda 3: la nota viaja con su señal, aunque el orden cambie
    meses, puestos = np.repeat([0, 1], 50), np.array([[0, 1, 2], [2, 0, 1]])
    s = pd.DataFrame({'moneda': [0, 1, 2, 0], 'enciende': [5, 5, 40, 90], 'apaga': [6, 7, 43, 94], 'puesto': [0, 1, 2, 1],
                      'peso': [0.1, 0.2, 0.3, 0.4]})
    duracion = dict(zip(s['peso'], zip(s['apaga'] - s['enciende'], s['puesto'])))
    for salto in range(1, 100):
        r = v2.mover_calendario(s, puestos, meses, salto)
        assert r['enciende'].is_monotonic_increasing and sorted(r['peso']) == s['peso'].tolist()
        for fila in r.itertuples():
            assert (fila.puesto == duracion[fila.peso][1] and fila.apaga == min(fila.enciende + duracion[fila.peso][0], 98)
                    and fila.enciende == (s.loc[s['peso'] == fila.peso, 'enciende'].iloc[0] + salto) % 100)
    assert 'peso' not in v2.mover_calendario(s.drop(columns='peso'), puestos, meses, 7)


def test_mover_el_calendario_conserva_duracion_y_simultaneidad():
    d = _pequeno()
    s, meses = d.senales(v2.PRINCIPAL), mes_de_cada_hora(d.mercado.horas)
    for salto in [2160, 3001, len(meses) - 2160]:
        a = v2.mover_calendario(s, d.puestos, meses, salto)
        assert (np.diff(a['enciende']) >= 0).all() and len(a) == len(s)
        juntas = s.assign(nueva=(s['enciende'] + salto) % len(meses)).sort_values(['nueva', 'puesto'], ignore_index=True)
        assert (a['enciende'] == juntas['nueva']).all() and (a['puesto'] == juntas['puesto']).all()
        completas = a['apaga'] < len(meses) - 2
        assert (a['apaga'] - a['enciende'] == juntas['apaga'] - juntas['enciende'])[completas].all()
        lista = d.puestos[meses[a['enciende']], a['puesto']]
        assert (a['moneda'] == lista)[lista >= 0].all()


def _rival_simple(m: Mercado, listas: np.ndarray, c: CostosCartera, p: float) -> list[float]:
    """El rival de la prueba 4 escrito aparte: una sola cuenta, hora por hora. Devuelve su capital en cada cierre.

    No usa ninguna fórmula para saber cuánto comprar. En cada ajuste prueba cantidades, hace las cuentas de las compras
    y las ventas, y se queda con la mayor que cumple la regla. En la hora i solo mira la columna i.
    """
    des = c.deslizamiento(m.monedas)
    efectivo, tiene, curva, lista, faltan = 20_000.0, {}, [], [], set()
    for i, hora in enumerate(m.horas):
        if hora.day == 1 and hora.hour == 0:
            lista = [k for k in listas[(hora.year - m.horas[0].year) * 12 + hora.month - m.horas[0].month] if k >= 0]
            faltan = {*tiene, *lista}
        precio = {k: m.abre[k, i] for k in {*tiene, *lista}}
        abiertas = [k for k in precio if m.opera[k, i]]

        def operar(x: float) -> tuple[float, dict]:
            """Deja x USDT en cada moneda abierta de la lista, y vende las demás abiertas."""
            caja, quedan = efectivo, dict(tiene)
            for k in abiertas:
                meta = x if k in lista else 0.0
                cambio = meta - tiene.get(k, 0) * precio[k]
                caja -= cambio * ((1 + des[k]) * (1 + c.comision) if cambio > 0 else (1 - des[k]) * (1 - c.comision))
                quedan[k] = meta / precio[k]
            return caja, {k: u for k, u in quedan.items() if u}

        def cumple(x: float) -> bool:
            """Ni una moneda pasa de su parte, ni la cuenta de su proporción invertida."""
            caja, quedan = operar(x)
            invertido = sum(u * precio[k] for k, u in quedan.items())
            return x * len(lista) <= p * (caja + invertido) and invertido <= p * (caja + invertido)

        if faltan & {*abiertas}:
            faltan -= {*abiertas}
            bajo, alto = 0.0, 2 * (efectivo + sum(u * precio[k] for k, u in tiene.items()))
            for _ in range(80):
                medio = (bajo + alto) / 2
                bajo, alto = (medio, alto) if cumple(medio) else (bajo, medio)
            efectivo, tiene = operar(bajo)
        curva.append(efectivo + sum(u * m.cierra[k, i] for k, u in tiene.items()))
    return curva


def _con_cierres(d: v2.Datos, semilla: int) -> Mercado:
    """El mismo mercado con pausas al empezar los meses. Algunas monedas no vuelven en todo el mes, o nunca."""
    opera, g = d.mercado.opera.copy(), np.random.default_rng(semilla)
    for mes in pd.date_range(d.mercado.horas[0], d.mercado.horas[-1], freq='MS'):
        a = d.mercado.hora(mes)
        for k in range(len(opera)):
            opera[k, a:a + g.choice([0, 0, 0, 1, 5, 40, 800])] = False
    opera[g.integers(2, len(opera)), g.integers(3_000, 7_000):] = False
    # Como en un mercado de verdad, el precio de una hora sin operaciones es el último
    ultimo = np.maximum.accumulate(np.where(opera, np.arange(opera.shape[1]), 0), axis=1)
    cierra = np.take_along_axis(d.mercado.cierra, ultimo, axis=1)
    abre = np.where(opera, d.mercado.abre, cierra)
    return Mercado(**{**vars(d.mercado), 'opera': opera, 'abre': abre, 'cierra': cierra})


def test_rival_segunda_version_coincide():
    d, c, distintas = _pequeno(), CostosCartera().por(5), 0        # costos altos, para que se note un error
    for m in [d.mercado, _con_cierres(d, 0), _con_cierres(d, 1), _con_cierres(d, 2)]:
        for listas in [d.puestos, d.puestos_de(v2.COMPARACION)]:
            proporciones = np.array([0.0, 0.3, 0.97, 1.0])
            curvas = np.concatenate(list(v2.curva_del_rival(m, listas, c, proporciones)), axis=1)
            final, caida = v2.rival(m, listas, c, proporciones)
            for k, p in enumerate(proporciones):
                otra = np.array(_rival_simple(m, listas, c, p))
                assert np.allclose(curvas[k], otra, rtol=1e-9), p
                assert math.isclose(final[k], otra[-1], rel_tol=1e-9)
                con_inicio = np.r_[20_000, otra]
                assert math.isclose(caida[k], (1 - con_inicio / np.maximum.accumulate(con_inicio)).max(), abs_tol=1e-9)
            distintas += len(np.unique(final.round(2)))
    assert distintas >= 24


def test_el_rival_no_usa_el_futuro():
    # Dos mercados iguales hasta la hora h. Después cambian los precios y qué monedas operan. Hasta h, el rival hace
    # lo mismo (segunda auditoría, R2-02)
    d, g = _pequeno(3), np.random.default_rng(0)
    uno = _con_cierres(d, 3)
    for h in [0, 1, 2, 6, 30, 744, 745, 750, 790, 2_900, *g.integers(0, uno.abre.shape[1] - 1, 25)]:
        otro = {n: getattr(uno, n).copy() for n in ('abre', 'cierra', 'opera')}
        otro['opera'][:, h + 1:] = g.random(otro['opera'][:, h + 1:].shape) < 0.5
        for n in ('abre', 'cierra'):
            otro[n][:, h + 1:] *= g.uniform(0.3, 3, (len(uno.abre), 1))
        dos = Mercado(**{**vars(uno), **otro})
        a, b = (np.concatenate(list(v2.curva_del_rival(m, d.puestos, CostosCartera(), np.array([0.2, 1.0]))), axis=1)
                for m in (uno, dos))
        assert np.array_equal(a[:, :h + 1], b[:, :h + 1]), h
        assert h > 9_000 or not np.allclose(a, b)


def test_el_rival_solo_opera_con_mercado():
    # La primera hora no opera y su último precio es 100. La segunda abre en 50 y el mes termina en 75. Comprar al
    # precio viejo dejaba al rival en cero, y a la estrategia con un rival más débil (auditoría, H07)
    horas = pd.date_range('2020-01-01', '2020-01-31 23:00', freq='h')
    abre = np.r_[100, np.linspace(50, 75, len(horas) - 1)][None, :]
    m = Mercado(horas, ['A'], abre, abre, abre, np.arange(len(horas))[None, :] > 0, abre, np.array([10 ** 9]), {}, ('', ''))
    ganancia, p = v2.mejor_rival(m, np.array([[0]]), CostosCartera(), 0.10)
    assert p == 1 and math.isclose(ganancia, 20_000 / (1.001 * 1.001) * 1.5 - 20_000)


def _cambio_de_moneda(vuelve: int | None) -> Mercado:
    """En enero hay que tener B y en febrero A. B no opera desde el 1 de febrero, y vuelve tras `vuelve` horas o nunca."""
    horas = pd.date_range('2020-01-01', '2020-02-29 23:00', freq='h')
    f, precio, opera = 31 * 24, np.full((2, len(horas)), 100.0), np.ones((2, len(horas)), dtype=bool)
    abre, cierra = precio.copy(), precio.copy()
    abre[0, f + 1:f + 3] = cierra[0, f:f + 2] = 90
    abre[0, f + 3:] = cierra[0, f + 2:] = 110
    opera[1, f:None if vuelve is None else f + vuelve] = False
    return Mercado(horas, ['A', 'B'], abre, np.minimum(abre, cierra), cierra, opera, precio, np.array([10 ** 9] * 2), {}, ('', ''))


def _capital_del_rival(m: Mercado, listas: list, costos: CostosCartera, *proporciones: float) -> np.ndarray:
    """Capital del rival al cierre de cada hora. Una fila por proporción."""
    return np.concatenate(list(v2.curva_del_rival(m, np.array(listas), costos, np.array(proporciones))), axis=1)


def test_lo_que_no_se_puede_vender_queda_inmovilizado():
    # El ejemplo de la segunda auditoría (R2-02). Antes, si B no volvía nunca, el rival la cambiaba por efectivo a un
    # precio que ya no existía, y si volvía a las dos horas esperaba. Al decidir no se sabe cuál de las dos cosas pasará
    costo, f = 1.001 * 1.001, 31 * 24
    nunca, pronto = (_capital_del_rival(_cambio_de_moneda(x), [[1], [0]], CostosCartera(), 0.5, 1.0) for x in (None, 2))
    assert np.array_equal(nunca[:, :f + 2], pronto[:, :f + 2])
    # Todo invertido en B: no hay efectivo para comprar A. Si B no vuelve, se queda así hasta el final
    assert np.allclose(nunca[1], 20_000 / costo)
    # Si vuelve, la vende a 100 y compra A a 90
    cobra = 20_000 / costo * 0.999 * 0.999
    assert math.isclose(pronto[1, -1], cobra / costo / 90 * 110)
    # Con la mitad en B, esa mitad sigue invertida: no puede comprar A con la otra (tercera auditoría, R3-01)
    b = 10_000 / (1 + 0.5 * (costo - 1))
    efectivo = 20_000 - b * costo
    assert np.allclose(nunca[0], b + efectivo) and math.isclose(b / (b + efectivo), 0.5)
    # Al vender B, compra A con la mitad de lo que tenga
    efectivo += b * 0.999 * 0.999
    compra = 0.5 * efectivo / (1 + 0.5 * (costo - 1))
    assert math.isclose(pronto[0, -1], efectivo - compra * costo + compra / 90 * 110)


def test_mientras_espera_el_rival_se_sigue_valorando():
    # En febrero vende B y se queda con A. B está cerrada, y A cae 10 % en las dos primeras horas
    m, listas = _cambio_de_moneda(None), np.array([[0, 1], [0, -1]])
    assert _capital_del_rival(m, listas, GRATIS, 1.0)[0, [31 * 24 - 1, 31 * 24, -1]].tolist() == [20_000, 19_000, 21_000]
    assert math.isclose(v2.rival(m, listas, GRATIS, np.array([1.0]))[1][0], 0.05)
    # Si falta la lista de un mes se detiene, en vez de terminar antes
    _debe_fallar(ValueError, _capital_del_rival, m, listas[:1], GRATIS, 1.0)


def test_invertir_mas_no_siempre_gana_mas():
    # Una prueba suponía que el mejor rival siempre está pegado a la caída permitida (cuarta auditoría, B14). Aquí A sube
    # 50 % en enero y baja 40 % en febrero: 20.000 (1 + 0,5p) (1 - 0,4p) es máximo con p = 25 %
    horas = pd.date_range('2020-01-01', '2020-02-29 23:00', freq='h')
    f, abre = 31 * 24, np.full((1, len(horas)), 100.0)
    abre[0, f:], abre[0, f + 1:] = 150, 90
    m = Mercado(horas, ['A'], abre, abre, np.c_[abre[:, 1:], abre[:, -1]], abre > 0, abre, np.array([10 ** 9]), {}, ('', ''))
    ganancia, p = v2.mejor_rival(m, np.zeros((2, 1), dtype=int), GRATIS, 0.15)
    assert math.isclose(ganancia, 250) and p == 0.25
    ganancias = v2.rival(m, np.zeros((2, 1), dtype=int), GRATIS, np.array([0.249, 0.251]))[0] - 20_000
    assert (ganancias < 250).all()


def test_lo_inmovilizado_cuenta_dentro_de_la_proporcion():
    # El ejemplo de la tercera auditoría (R3-01). Con el 50 %, 10.000 de los 20.000 están en B, que deja de operar.
    # El rival compraba 10.000 más en A, que sube 10 %: quedaba con el 100 % invertido y ganaba 1.000
    horas = pd.date_range('2020-01-01', '2020-02-29 23:00', freq='h')
    f, abre, opera = 31 * 24, np.full((2, len(horas)), 100.0), np.ones((2, len(horas)), dtype=bool)
    cierra = abre.copy()
    cierra[0, f:] = abre[0, f + 1:] = 110
    opera[1, f:] = False
    m = Mercado(horas, ['A', 'B'], abre, abre, cierra, opera, abre, np.array([10 ** 9] * 2), {}, ('', ''))
    assert (_capital_del_rival(m, [[1], [0]], GRATIS, 0.5) == 20_000).all()
    assert v2.mejor_rival(m, np.array([[1], [0]]), CostosCartera(), 1.0) == (0.0, 0.0)

    def reparte(p: float, valor: list, efectivo: float, en_lista: list, opera: list) -> tuple[list, float]:
        nuevo, queda = v2.repartir(np.array([valor], dtype=float), np.array([efectivo]), np.array([p]), np.array(en_lista) == 1,
                                   np.array(opera) == 1, np.zeros(len(valor)), np.zeros(len(valor)))
        return nuevo[0].tolist(), queda[0]
    # Quiere invertir el 30 % de 20.000 y ya tiene 2.000 inmovilizados: le quedan 4.000 para las otras dos
    assert reparte(0.3, [2_000, 0, 0], 18_000, [0, 1, 1], [0, 1, 1]) == ([2_000, 2_000, 2_000], 14_000)
    # Si lo inmovilizado ya pasa de la proporción, vende lo demás y no compra nada
    assert reparte(0.1, [2_000, 500, 500], 17_000, [0, 1, 1], [0, 1, 1]) == ([2_000, 0, 0], 18_000)
    # Una de la lista que no opera y pesa de más: las otras se reparten lo que deja. Si pesa de menos, cada una se
    # queda en su parte, y lo que falta de esa espera en efectivo
    assert reparte(1.0, [12_000, 4_000, 4_000], 0, [1, 1, 1], [0, 1, 1]) == ([12_000, 4_000, 4_000], 0)
    assert reparte(0.6, [1_000, 0, 0], 19_000, [1, 1, 1], [0, 1, 1]) == ([1_000, 4_000, 4_000], 11_000)
    # 3 * 0.1 le da a Python 0.30000000000000004, pero no queda nada que invertir
    assert reparte(0.1, [0.3, 0], 2.7, [0, 1], [0, 1]) == ([0.3, 0], 2.7)
    # Un mes sin ninguna moneda en la lista: vende todo
    assert reparte(1.0, [500, 700], 0, [0, 0], [1, 1]) == ([0, 0], 1_200)


def test_repartir_cumple_la_regla():
    # Lo que dice la regla, comprobado sin usar ninguna de las dos versiones, en 40.000 ajustes al azar
    g, casos = np.random.default_rng(0), np.zeros(4, dtype=int)
    for _ in range(1_000):
        k, n = int(g.integers(1, 9)), 40
        en_lista, opera, p = g.random(k) < 0.6, g.random(k) < 0.7, np.r_[0, 1, g.random(n - 2)]
        valor = g.lognormal(7, 2, (n, k)) * (g.random((n, k)) < 0.6)
        efectivo, compra, vende = g.lognormal(8, 2, n) * (g.random(n) < 0.8) + 1, g.uniform(0, 0.02, k), g.uniform(0, 0.02, k)
        nuevo, queda = v2.repartir(valor, efectivo, p, en_lista, opera, compra, vende)
        cambio, invertido, quieto = nuevo - valor, nuevo.sum(axis=1), valor[:, ~opera].sum(axis=1)
        capital, libres = invertido + queda, en_lista & opera
        # El dinero que falta son los costos, y nunca gasta más del que tiene
        costo = np.maximum(cambio, 0) @ compra + np.maximum(-cambio, 0) @ vende
        assert np.allclose(capital + costo, efectivo + valor.sum(axis=1), rtol=1e-12, atol=0) and (queda > -1e-9 * capital).all()
        # Lo que no opera no se toca, y lo que salió de la lista se vende
        assert (cambio[:, ~opera] == 0).all() and (nuevo[:, opera & ~en_lista] == 0).all()
        # Lo invertido no pasa de la proporción. Solo la pasa lo inmovilizado, y entonces no hay nada más
        pasa = invertido > p * capital * (1 + 1e-9)
        assert np.allclose(invertido[pasa], quieto[pasa], rtol=1e-12)
        if libres.any():
            partes = nuevo[:, libres]
            assert (partes == partes[:, :1]).all() and (partes[:, 0] <= p * capital / en_lista.sum() * (1 + 1e-9)).all()
            # Y no deja dinero sin usar: si pudiera comprar más, estaría en uno de los dos topes
            en_su_parte = np.isclose(partes[:, 0], p * capital / en_lista.sum(), rtol=1e-8, atol=1e-9)
            en_el_total = np.isclose(invertido, p * capital, rtol=1e-8, atol=1e-9)
            assert (en_su_parte | en_el_total | pasa).all()
            casos += [en_su_parte.sum(), (en_el_total & ~en_su_parte).sum(), pasa.sum(), (partes[:, 0] > 0).sum()]
    assert (casos > 500).all(), casos


def test_cada_proporcion_es_una_cuenta_aparte():
    # El ejemplo de la tercera auditoría (R3-02): el rival del 100 % daba 35.750 solo y 34.375 junto al del 50 %, porque
    # ajustaba cuando volvía a operar una moneda que solo tenía el otro
    horas = pd.date_range('2020-01-01', '2020-03-31 23:00', freq='h')
    f, h = 31 * 24, 60 * 24
    abre, opera = np.full((4, len(horas)), 100.0), np.ones((4, len(horas)), dtype=bool)         # A, B, C y D
    abre[3, f:] = [80, *[120] * (h - f), 180, *[270] * (len(horas) - h - 2)]
    cierra = np.c_[abre[:, 1:], abre[:, -1]]
    opera[1, f:] = opera[0, h] = False
    ejemplo = Mercado(horas, list('ABCD'), abre, abre, cierra, opera, abre, np.array([10 ** 9] * 4), {}, ('', ''))
    # En febrero B se lleva 10.000 de los 18.000, y A y D se reparten 8.000. En marzo B y A ocupan 14.000 de los 20.000:
    # C y D, 3.000 cada una. Una hora después D vale 4.500, A se vende, y C y D quedan en 5.750. D sube 50 %
    assert math.isclose(_capital_del_rival(ejemplo, [[1, 3], [0, 3], [2, 3]], GRATIS, 1.0)[0, -1], 10_000 + 5_750 * 2.5)
    d = _pequeno()
    for m, listas, c in [(ejemplo, [[1, 3], [0, 3], [2, 3]], GRATIS), (ejemplo, [[1, 3], [0, 3], [2, 3]], CostosCartera()),
                         *((_con_cierres(d, s), d.puestos, CostosCartera()) for s in range(3))]:
        final, caida = v2.rival(m, np.array(listas), c, v2.PROPORCIONES)
        for k in [0, 1, 70, 500, 1000]:
            solo, acompanado = (v2.rival(m, np.array(listas), c, v2.PROPORCIONES[q]) for q in ([k], sorted({k, 500, 1000})))
            for otro, columna in [(solo, 0), (acompanado, sorted({k, 500, 1000}).index(k))]:
                assert math.isclose(otro[0][columna], final[k], rel_tol=1e-12), k
                assert math.isclose(otro[1][columna], caida[k], abs_tol=1e-12), k


def test_el_rival_sin_costos_ni_cierres_es_una_multiplicacion():
    # Si todo opera y no hay costos, cada mes multiplica el capital por 1 + p por la subida promedio de la lista
    d = _pequeno(2)
    m = Mercado(**{**vars(d.mercado), 'opera': np.ones_like(d.mercado.opera)})
    meses = mes_de_cada_hora(m.horas)
    for listas in [d.puestos, d.puestos_de(v2.COMPARACION)]:
        capital = np.full(3, 20_000.0)
        for mes, lista in enumerate(listas):
            horas = np.flatnonzero(meses == mes)
            siguiente = m.abre[:, horas[-1] + 1] if horas[-1] + 1 < len(meses) else m.cierra[:, -1]
            subida = np.mean([siguiente[k] / m.abre[k, horas[0]] - 1 for k in lista if k >= 0])
            capital *= 1 + np.array([0.0, 0.35, 1.0]) * subida
        assert np.allclose(v2.rival(m, listas, GRATIS, np.array([0.0, 0.35, 1.0]))[0], capital, rtol=1e-12)


def test_el_rival_ajusta_lo_que_opera_y_lo_demas_despues():
    # B no opera al empezar. A se compra de inmediato, sin esperarla, y vuelva B o no la compra es la misma (R2-02)
    def curva(b_opera: list[bool]) -> np.ndarray:
        abre = np.array([[100, 110, 110, 110], [50, 50, 50, 50]], dtype=float)
        cierra = np.array([[110, 110, 110, 110], [50, 50, 50, 55]], dtype=float)
        opera = np.array([[True] * 4, b_opera])
        m = Mercado(pd.date_range('2020-01-01', periods=4, freq='h'), ['A', 'B'], abre, abre, cierra, opera, abre,
                    np.array([10 ** 9] * 2), {}, ('', ''))
        return np.concatenate(list(v2.curva_del_rival(m, np.array([[0, 1]]), GRATIS, np.array([1.0]))), axis=1)[0]
    assert curva([False] * 4).tolist() == [21_000, 21_000, 21_000, 21_000]      # la parte de B se queda en efectivo
    assert curva([False, False, True, True]).tolist() == [21_000, 21_000, 21_000, 22_050]


def test_mejor_rival_respeta_la_caida():
    d = _pequeno(1)
    final, caida = v2.rival(d.mercado, d.puestos, CostosCartera(), v2.PROPORCIONES)
    for limite in [0.0, 0.02, 0.1, 1.0]:
        ganancia, p = v2.mejor_rival(d.mercado, d.puestos, CostosCartera(), limite)
        k = round(p * 1000)
        assert caida[k] <= limite + 1e-9 and math.isclose(ganancia, final[k] - 20_000)
        assert not ((final > final[k]) & (caida <= limite)).any()
    assert v2.mejor_rival(d.mercado, d.puestos, CostosCartera(), 0.0) == (0.0, 0.0)


def test_sorteo_de_meses():
    s = v2.sortear_meses(71)
    assert s.shape == (10_000, 71) and s.min() == 0 and s.max() == 70
    for k in range(0, 66, 6):
        assert ((np.diff(s[:, k:k + 6], axis=1) % 71) == 1).all()       # seis seguidos; después del último va el primero
    assert (np.diff(s[:, 5:7], axis=1) % 71 != 1).mean() > 0.9           # entre bloques, no
    assert np.array_equal(s, v2.sortear_meses(71)) and abs(np.bincount(s.ravel()).std() / 10_000) < 0.02


def test_suerte_maxima_a_escala_conocida():
    # Con días independientes, el Sharpe diario de pura suerte tiene desviación 1/raíz(días)
    dias = pd.date_range('2020-01-01', '2025-11-30', freq='D')
    g, sorteos = np.random.default_rng(3), v2.sortear_meses(71)
    una = np.mean([v2.suerte_maxima(g.normal(0.5, 1, (len(dias), 1)), dias, sorteos) for _ in range(12)]) * math.sqrt(len(dias))
    assert 1.35 < una < 1.95, una                                       # 1,64 en teoría; quitarle la media es lo que se prueba
    muchas = v2.suerte_maxima(g.normal(0, 1, (len(dias), 27)), dias, sorteos) * math.sqrt(len(dias))
    assert 2.4 < muchas < 3.6, muchas                                   # 2,9 en teoría
    iguales = v2.suerte_maxima(np.repeat(g.normal(0, 1, (len(dias), 1)), 27, axis=1), dias, sorteos) * math.sqrt(len(dias))
    assert iguales < 2.2, iguales                                       # 27 copias de una idea no son 27 intentos
    assert v2.suerte_maxima(np.zeros((len(dias), 2)), dias, sorteos) == 0


def test_remuestrear_por_sumas_es_igual_que_dia_por_dia():
    # suerte_maxima e intervalo_diferencia suman por mes para ir rápido. Aquí se arma cada serie completa
    dias = pd.date_range('2022-06-01', '2023-07-31', freq='D')
    g, sorteos = np.random.default_rng(2), v2.sortear_meses(14)[:40]
    x = g.normal(0.001, 0.01, (len(dias), 3)) * [1, 2, 0.5]
    por_mes = [np.flatnonzero((dias.year == a) & (dias.month == b)) for a, b in dict.fromkeys(zip(dias.year, dias.month))]
    series = [np.concatenate([por_mes[k] for k in fila]) for fila in sorteos]
    centradas = x - x.mean(axis=0)
    maximos = [(centradas[s].mean(axis=0) / x.std(axis=0, ddof=1)).max() for s in series]
    assert math.isclose(v2.suerte_maxima(x, dias, sorteos), np.percentile(maximos, 95), rel_tol=1e-9)
    diferencias = [(x[s, 0].mean() / x[s, 0].std(ddof=1) - x[s, 1].mean() / x[s, 1].std(ddof=1)) * math.sqrt(365) for s in series]
    r = v2.intervalo_diferencia(x[:, 0], x[:, 1], dias, sorteos)
    assert np.allclose(r['intervalo'], np.percentile(diferencias, [2.5, 97.5]), rtol=1e-9)
    assert (r['sorteos_quietos'], r['sin_quietos'], r['limite_inferior']) == (0, None, r['intervalo'][0])


def test_intervalo_de_la_diferencia():
    dias = pd.date_range('2020-01-01', '2025-11-30', freq='D')
    g, sorteos = np.random.default_rng(1), v2.sortear_meses(71)
    a = g.normal(0, 0.01, len(dias))
    assert v2.intervalo_diferencia(a, a, dias, sorteos)['intervalo'] == (0, 0)
    abajo, arriba = v2.intervalo_diferencia(a + 0.002, a, dias, sorteos)['intervalo']
    real = ((a + 0.002).mean() / a.std(ddof=1) - a.mean() / a.std(ddof=1)) * math.sqrt(365)
    assert 0 < abajo < real < arriba
    abajo, arriba = v2.intervalo_diferencia(a, g.normal(0, 0.01, len(dias)), dias, sorteos)['intervalo']
    assert abajo < 0 < arriba


def test_un_dia_sin_rendimiento_deja_el_intervalo_indefinido():
    # Sexta auditoría, B26: pandas suma el mes saltando el día que falta. Daba 19,10 y 8,07 en el ejemplo de ChatGPT
    dias, g, sorteos = pd.date_range('2020-01-01', '2025-11-30', freq='D'), np.random.default_rng(1), v2.sortear_meses(71)
    a, b = g.normal(0.01, 0.01, len(dias)), g.normal(0, 0.01, len(dias))
    antes = v2.intervalo_diferencia(a, b, dias, sorteos)
    assert not v2.cifras_indefinidas(antes) and not np.isnan(v2.suerte_maxima(np.column_stack([a, b]), dias, sorteos))
    for falta in (0, 700, len(dias) - 1):
        x = a.copy()
        x[falta] = math.nan
        for r in (v2.intervalo_diferencia(x, b, dias, sorteos), v2.intervalo_diferencia(b, x, dias, sorteos)):
            assert v2.cifras_indefinidas(r) == ['intervalo, 1', 'intervalo, 2', 'limite_inferior']
        assert math.isnan(v2.suerte_maxima(np.column_stack([b, x]), dias, sorteos))


def test_una_cuenta_quieta_vale_cero_y_decide_lo_mas_exigente():
    # Regla aprobada por Kaiser el 27 de diciembre de 2026 (cuarta auditoría, R4-03). Antes una división entre cero valía 0
    # sin decirlo, y no se distinguía de una cuenta cuyo Sharpe no existe
    horas = pd.date_range('2020-01-01', periods=24 * 10, freq='h')
    assert v2.sharpe_de(pd.Series(20_000.0, index=horas))[0] == 0
    # Una que gana 0,1 % exacto cada día se mueve sin desviación. El redondeo dejaba dividir, y daba un número enorme
    siempre_igual = pd.Series(20_000 * 1.001 ** (np.arange(240) // 24 + 1), index=horas)
    assert math.isnan(v2.sharpe_de(siempre_igual)[0])
    x = pd.Series(20_000 + 50 * np.random.default_rng(0).normal(size=240).cumsum(), index=horas)
    assert v2.sharpe_de(x)[0] == validacion.sharpe_diario(x, 20_000)[0]

    # El ejemplo de ChatGPT: B pierde 15 % el primer día y no vuelve a operar. En 3.494 sorteos no toca ese día
    dias = pd.date_range('2020-01-01', '2025-11-30', freq='D')
    a, b, sorteos = np.where(np.arange(len(dias)) % 2, 0.011, -0.01), np.zeros(len(dias)), v2.sortear_meses(71)
    b[0] = -0.15
    r = v2.intervalo_diferencia(a, b, dias, sorteos)
    assert r['sorteos_quietos'] == (sorteos != 0).all(axis=1).sum() == 3_494
    assert np.allclose(r['intervalo'], [0.87434, 1.61352], atol=1e-5)
    # Contra una cuenta que perdió, contar 0 es lo más exigente. Contra una que ganó, lo es quitar esos sorteos
    assert r['limite_inferior'] == r['intervalo'][0] < r['sin_quietos'][0]
    b[:31] = np.where(np.arange(31) % 2, 0.02, -0.01)
    r = v2.intervalo_diferencia(a, b, dias, sorteos)
    assert r['sorteos_quietos'] == 3_494 and r['limite_inferior'] == r['sin_quietos'][0] < r['intervalo'][0]
    quietos = (sorteos != 0).all(axis=1)
    assert r['sin_quietos'] == v2.intervalo_diferencia(a, b, dias, sorteos[~quietos])['intervalo']
    # También cuenta si la quieta es la estrategia. Si lo son todos los sorteos, no se demuestra nada
    assert v2.intervalo_diferencia(b, a, dias, sorteos)['sorteos_quietos'] == 3_494
    r = v2.intervalo_diferencia(a, np.zeros(len(dias)), dias, sorteos)
    assert (r['sorteos_quietos'], r['sin_quietos'], r['limite_inferior']) == (10_000, None, 0) and r['intervalo'][0] > 0
    assert v2.decidir(set(range(1, 9)), 0.1, 0.0, r['limite_inferior']) == 'mejora sin demostrar'
    # Si en un solo sorteo el Sharpe no existe, el intervalo queda indefinido y la validación se detiene
    b[:] = 0.001
    b[-30:] = np.linspace(-0.01, 0.01, 30)
    r = v2.intervalo_diferencia(a, b, dias, sorteos)
    assert v2.cifras_indefinidas(r) == ['intervalo, 1', 'intervalo, 2', 'limite_inferior']
    # En la prueba 6b pasa lo mismo: una variante que nunca operó vale 0, y una sin desviación la deja indefinida
    normal = np.random.default_rng(4).normal(0, 0.01, len(dias))
    sola, con_quieta, con_rara = (v2.suerte_maxima(np.column_stack(x), dias, sorteos)
                                  for x in ([normal], [normal, np.zeros(len(dias))], [normal, np.full(len(dias), 0.001)]))
    assert sola > 0.03 and math.isclose(sola, con_quieta, rel_tol=1e-12) and math.isnan(con_rara)


def test_tipo_de_mes_a_mano():
    horas = pd.date_range('2020-01-01', '2020-03-31 23:00', freq='h')
    precio = np.ones((3, len(horas)))
    precio[0] = np.select([horas.month == 1, horas.month == 2], [np.linspace(100, 120, len(horas)), 50.0], 200.0)
    cierra = precio.copy()
    cierra[0, 743], cierra[0, 743 + 29 * 24], cierra[0, -1] = 120, 40, 208       # +20 %, -20 % y +4 %
    precio[0, 0] = 100
    m = Mercado(horas, ['A', 'B', 'C'], precio, precio, cierra, precio > 0, precio, np.zeros(3, int), {}, ('', ''))
    assert v2.tipo_de_cada_mes(m, np.array([[0], [0], [0]])).tolist() == ['subida', 'caída', 'lateral']
    # Con B, que no se mueve, el promedio de enero es +10 % y el de febrero -10 %
    assert v2.tipo_de_cada_mes(m, np.array([[0, 1], [1, 0], [0, 1]])).tolist() == ['subida', 'caída', 'lateral']
    assert v2.tipo_de_cada_mes(m, np.array([[0, 1, 2, 1, 2], [1, -1, -1, -1, -1], [1, -1, -1, -1, -1]])).tolist() == ['lateral'] * 3


def test_un_cambio_de_cinco_por_ciento_es_lateral():
    # 105 / 100 - 1 le da a Python 0.050000000000000044 (auditoría, H03)
    horas = pd.date_range('2020-01-01', '2020-01-31 23:00', freq='h')
    abre = np.full((30, len(horas)), 100.0)
    for cierre, tipo in [(105, 'lateral'), (95, 'lateral'), (105.001, 'subida'), (94.999, 'caída')]:
        m = Mercado(horas, [str(k) for k in range(30)], abre, abre, np.full_like(abre, cierre), abre > 0, abre,
                    np.zeros(30, int), {}, ('', ''))
        assert v2.tipo_de_cada_mes(m, np.arange(30)[None, :]).tolist() == [tipo], cierre


def test_las_tres_decisiones():
    todas = set(range(1, 9))
    assert v2.decidir(todas, 1.0, 0.5, 0.01) == 'mejora demostrada'
    assert v2.decidir({1, 2, 3, 8}, 1.0, 0.5, 0.01) == 'mejora demostrada'
    assert v2.decidir(todas, 1.0, 0.5, 0.0) == v2.decidir({1, 3, 8}, 1.0, 0.5, 0.01) == 'mejora sin demostrar'
    for falta in (1, 3, 8):
        assert v2.decidir(todas - {falta}, 1.0, 0.5, 0.01) == 'no mejora', falta
    assert v2.decidir(todas, 0.5, 0.5, 0.01) == v2.decidir(todas, -0.1, -0.5, 0.01) == v2.decidir(todas, 0.4, 0.5, 1) == 'no mejora'


def test_limites_de_las_ocho_pruebas():
    # Justo en el límite aprueba o falla según diga la regla; un paso más allá, lo contrario
    bien = {'costos_por_1_5': 1, 'stops_al_minimo': 1, 'mezclas_que_ganan': 950, 'sharpe_hasta_2022': 1.0,
            'sharpe_desde_2023': 0.70, 'azar_superado': 995, 'ganancia': 100,
            'rivales': {'x': {'ganancia': 99}, 'y': {'ganancia': -5}}, 'mensual_limite_inferior': 0.001,
            'sharpe_corregido': 0.95, 'sharpe_anual': 1.3, 'sharpe_de_la_suerte': 1.29,
            'sensibilidad': {'a': 1, 'b': 1}, 'parada': '', 'por_tipo_de_mes': {'subida': 1, 'caída': -3000, 'lateral': 0}}
    assert {k for k, regla in v2.APRUEBA_SI.items() if regla(bien)} == set(range(1, 9))
    for numero, cambio in [(1, {'costos_por_1_5': 0}), (1, {'stops_al_minimo': 0}), (1, {'mezclas_que_ganan': 949}),
                           (2, {'sharpe_desde_2023': 0.69}), (2, {'sharpe_hasta_2022': 0}), (3, {'azar_superado': 994}),
                           (2, {'sharpe_hasta_2022': -1.0, 'sharpe_desde_2023': -0.1}),
                           (4, {'rivales': {'x': {'ganancia': 100}, 'y': {'ganancia': -5}}}),
                           (4, {'rivales': {'x': {'ganancia': -5}, 'y': {'ganancia': 101}}}), (5, {'mensual_limite_inferior': 0}),
                           (6, {'sharpe_corregido': 0.949}), (6, {'sharpe_de_la_suerte': 1.3}),
                           (7, {'sensibilidad': {'a': 1, 'b': 0}}), (8, {'parada': '2022-01-01'}),
                           (8, {'por_tipo_de_mes': {'subida': 1, 'caída': -3001, 'lateral': 0}})]:
        falladas = {k for k, regla in v2.APRUEBA_SI.items() if not regla({**bien, **cambio})}
        assert falladas == {numero}, f"{cambio}: fallan {falladas}"


# =============================================================================
# 8. REGISTRO Y LAS OCHO PRUEBAS COMPLETAS
# =============================================================================

def _con_atr(v: pd.DataFrame, senal: np.ndarray) -> pd.DataFrame:
    return v.assign(senal=senal.astype(int), ATR14=_atr_diario(v))


def _tramposa(v: pd.DataFrame, entrada: int, salida: int) -> pd.DataFrame:
    """Hace trampa a propósito: mira cuánto subirá el precio en los próximos cinco días."""
    futuro = v['close'].shift(-entrada // 4) / v['close'] - 1
    return _con_atr(v, (futuro > 0.02 + salida / 1e5).to_numpy())


def _moneda_al_aire(v: pd.DataFrame, entrada: int, salida: int) -> pd.DataFrame:
    """Enciende y apaga sin mirar el precio."""
    g = np.random.default_rng([entrada, salida, *v['ticker'].iloc[0].encode()])
    return _con_atr(v, np.repeat(g.random(len(v) // 72 + 1) > 0.5, 72)[:len(v)])


def _validar(senal, semilla: int = 0, escondida: bool = False, avisar=lambda _: None,
             **k) -> tuple[dict, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Las ocho pruebas en pequeño, con un registro temporal que también se devuelve."""
    originales, recibe = (v2.REPETICIONES, v2.REMUESTREOS, v2.decidir), []
    v2.REPETICIONES, v2.REMUESTREOS = 40, 500
    v2.decidir = lambda *cifras: recibe.append(cifras) or originales[2](*cifras)
    try:
        with tempfile.TemporaryDirectory() as t:
            ruta, d = Path(t) / 'r.db', _pequeno(semilla, senal, **k)
            if escondida:
                correr_experimento_cartera(d.mercado, d.senales(v2.PRINCIPAL), 'otra', 'nadie la mencionó', {}, ruta=ruta)
            r, curva, diarios = v2.validar(d, avisar, senal, ruta=ruta)
            assert contar_intentos(ruta) == r['variantes'] == 27
            # Decide con las mismas cifras que informa
            aprobadas, *sharpes, limite = recibe[0]
            assert aprobadas == {p['numero'] for p in r['pruebas'] if p['aprobada']}
            assert [x * math.sqrt(365) for x in sharpes] == [r['sharpe_anual'], r['comparacion']['sharpe_anual']]
            assert limite == r['comparacion']['diferencia_sharpe_95']['limite_inferior']
            return r, curva, diarios, leer_registro(ruta)
    finally:
        v2.REPETICIONES, v2.REMUESTREOS, v2.decidir = originales


def test_una_regla_tramposa_aprueba():
    r = _validar(_tramposa)[0]
    assert r['aprobada'], [f"{p['nombre']}: {p['detalle']}" for p in r['pruebas'] if not p['aprobada']]
    assert [p['numero'] for p in r['pruebas']] == list(range(1, 9))


def test_una_regla_al_azar_no_aprueba():
    for semilla in range(2):
        r = _validar(_moneda_al_aire, semilla)[0]
        falladas = {p['numero'] for p in r['pruebas'] if not p['aprobada']}
        assert not r['aprobada'] and len(falladas) >= 3, falladas


def test_las_cifras_se_pueden_repetir_por_fuera():
    # Cada cifra de las ocho pruebas, calculada aquí por otro camino
    r, curva, todos, registro = _validar(tendencia, 2)
    d = _pequeno(2)
    m, s, capital = d.mercado, d.senales(v2.PRINCIPAL), curva['principal']
    dias = pd.date_range(m.horas[0], m.horas[-1], freq='D')

    def diarios(x: np.ndarray) -> np.ndarray:
        x = np.r_[20_000, np.asarray(x)[23::24]]
        return x[1:] / x[:-1] - 1

    def sharpe(x: np.ndarray) -> float:
        return diarios(x).mean() / diarios(x).std(ddof=1) * math.sqrt(365)

    def gana(senales: pd.DataFrame = s, **k) -> float:
        return _cuenta_simple(m, senales, k.get('costos', CostosCartera()), k.get('riesgo', RiesgoCartera()))[0][-1] - 20_000
    iguales = functools.partial(math.isclose, rel_tol=1e-9, abs_tol=1e-6)
    # Las corridas principales, con la segunda versión del motor
    assert iguales(r['ganancia'], gana()) and iguales(r['ganancia'], capital.iloc[-1] - 20_000)
    assert iguales(r['costos_por_1_5'], gana(costos=CostosCartera(0.0015, 0.00075, 0.0015)))
    assert iguales(r['stops_al_minimo'], gana(costos=CostosCartera(prob_stop_al_minimo=1)))
    mezclas = [simular(m, s, CostosCartera(prob_stop_al_minimo=0.5, semilla=k))[0][-1] for k in range(40)]
    assert r['mezclas_que_ganan'] == sum(x > 20_000 for x in mezclas) and len(set(mezclas)) > 5
    assert iguales(r['mezclas_percentiles']['5'], np.percentile(mezclas, 5) - 20_000)
    grandes = [m.monedas.index('BTC'), m.monedas.index('ETH')]
    suyas = m.senales[(480, 240)].query('moneda in @grandes').sort_values(['enciende', 'moneda'], ignore_index=True)
    medio = RiesgoCartera(0.005, 0.01)
    assert iguales(r['comparacion']['ganancia'], gana(suyas, riesgo=medio))
    assert iguales(r['sensibilidad']['stop a 2.4 ATR'], gana(riesgo=RiesgoCartera(multiplo_atr=2.4)))
    otra = v2.Variante('', monedas=24, entrada=480)
    assert iguales(r['sensibilidad']['24 monedas'], gana(d.senales(otra), riesgo=RiesgoCartera(0.01 / 24)))
    # Prueba 2
    corte = m.hora(pd.Timestamp('2023-01-01'))
    assert iguales(r['sharpe_hasta_2022'], sharpe(simular(m, s, hasta=corte)[0]))
    assert iguales(r['sharpe_desde_2023'], sharpe(simular(m, s, desde=corte)[0])) and iguales(r['sharpe_anual'], sharpe(capital))
    # Prueba 3
    n, meses, azar, abiertas = len(m.horas), mes_de_cada_hora(m.horas), [], 0
    for k in range(40):
        salto = int(np.random.default_rng(k).integers(2160, n - 2160 + 1))
        x = backtest_cartera(m, v2.mover_calendario(s, d.puestos, meses, salto))
        azar.append(x.curva['capital'].to_numpy())
        abiertas += int(x.metricas.loc['CUENTA', 'posiciones_abiertas'])
    assert r['azar_posiciones_sin_cerrar'] == abiertas
    assert r['azar_superado'] == sum(capital.iloc[-1] > x[-1] for x in azar)
    assert iguales(r['azar_percentiles']['50'], np.median([x[-1] - 20_000 for x in azar])) and r['agitacion'] == v2.agitacion(d)
    assert all(iguales(ensayo_ronda2.sharpe_rapido(x) * math.sqrt(365), sharpe(x)) for x in azar[:5])
    # También cuando la desviación es cero: antes daba un número enorme (quinta auditoría, B21)
    assert ensayo_ronda2.sharpe_rapido(np.full(240, 20_000.0)) == 0
    assert ensayo_ronda2.sharpe_rapido(np.r_[np.full(239, 20_000.0), 20_000.000000000004]) == 0
    assert math.isnan(ensayo_ronda2.sharpe_rapido(20_000 * 1.001 ** (np.arange(240) // 24 + 1)))
    # Prueba 4
    caida = float((1 - np.r_[20_000, capital] / np.maximum.accumulate(np.r_[20_000, capital])).max())
    listas = {'la lista': d.puestos, 'BTC y ETH': np.tile(grandes, (len(d.puestos), 1))}
    for nombre, lista in listas.items():
        x = r['rivales'][nombre]

        def caer(p: float) -> tuple[float, float]:
            y = np.r_[20_000, _rival_simple(m, lista, CostosCartera(), p)]
            return y[-1], float((1 - y / np.maximum.accumulate(y)).max())
        final, cayo = caer(x['invertido'])
        assert iguales(x['ganancia'], final - 20_000) and cayo <= caida + 1e-9
        for p in (x['invertido'] - 0.001, x['invertido'] + 0.001):      # un paso menos o uno más no gana más, o cae demasiado
            if 0 <= p <= 1:
                assert caer(p)[0] <= final + 1e-6 or caer(p)[1] > caida
    # Prueba 5
    fin = capital[(capital.index + HORA).is_month_start & (capital.index.hour == 23)].to_numpy()
    mensual = np.diff(np.r_[20_000, fin]) / np.r_[20_000, fin[:-1]] * 100
    g = np.random.default_rng(0)
    inicios = g.integers(0, 14, (500, 3))
    medias = [np.mean([mensual[(i + k) % 14] for i in fila for k in range(6)][:14]) for fila in inicios]
    assert len(mensual) == 14 and iguales(r['mensual_medio_pct'], mensual.mean())
    assert iguales(r['mensual_limite_inferior'], np.percentile(medias, 2.5))
    # Prueba 6, parte a: la varianza entre intentos es la del azar
    x = diarios(capital)
    z = (x - x.mean()) / x.std()
    normal, euler = NormalDist(), 0.5772156649015329
    esperado = ((1 - euler) * normal.inv_cdf(1 - 1 / 27) + euler * normal.inv_cdf(1 - 1 / (27 * math.e))) / math.sqrt(len(x) - 1)
    diario = x.mean() / x.std(ddof=1)
    error = math.sqrt(1 - (z ** 3).mean() * diario + ((z ** 4).mean() - 1) / 4 * diario ** 2)
    assert iguales(r['sharpe_corregido'], normal.cdf((diario - esperado) * math.sqrt(len(x) - 1) / error))
    assert 1 < r['sharpe_de_la_suerte'] < 5 and len(x) == len(dias)
    # Parte b: el mayor Sharpe de cada remuestreo. Los rendimientos que entrega son los que usa
    assert todos.shape == (len(dias), 27) and np.allclose(todos['principal'], x, atol=1e-12) and todos.index.equals(dias)
    sin_media, numero = todos - todos.mean(), (dias.year - 2022) * 12 + dias.month
    numero -= numero[0]
    maximos, diferencias, base = [], [], diarios(curva['comparacion'])
    for fila in inicios:
        meses_sorteados = [(i + k) % 14 for i in fila for k in range(6)][:14]
        elegidos = np.concatenate([np.flatnonzero(numero == k) for k in meses_sorteados])
        maximos.append((sin_media.to_numpy()[elegidos].mean(axis=0) / todos.std().to_numpy()).max())
        diferencias.append(np.subtract(*(y[elegidos].mean() / y[elegidos].std(ddof=1) for y in (x, base))))
    assert iguales(r['sharpe_de_la_suerte'], np.percentile(maximos, 95) * math.sqrt(365))
    # La comparación con BTC y ETH, en los mismos remuestreos
    intervalo = np.percentile(diferencias, [2.5, 97.5]) * math.sqrt(365)
    assert np.allclose(r['comparacion']['diferencia_sharpe_95']['intervalo'], intervalo, rtol=1e-9) and intervalo[0] < intervalo[1]
    # Prueba 8
    por_mes, total = np.diff(np.r_[20_000, fin]), {'subida': 0.0, 'caída': 0.0, 'lateral': 0.0}
    for k, (mes, fila) in enumerate(zip(pd.date_range(m.horas[0], m.horas[-1], freq='MS'), d.puestos)):
        a, b = m.hora(mes), m.hora(mes + pd.offsets.MonthBegin(1)) - 1
        cambio = np.mean([m.cierra[j, b] / m.abre[j, a] - 1 for j in fila if j >= 0])
        total['subida' if cambio > 0.05 else 'caída' if cambio < -0.05 else 'lateral'] += por_mes[k]
    assert all(iguales(r['por_tipo_de_mes'][t], x) for t, x in total.items())
    assert iguales(sum(r['por_anio'].values()), r['ganancia'])
    # En el registro queda cada corrida: 10 variantes, 2 de costos, 2 de períodos y 17 de la ronda 1
    propias = registro[registro['estrategia'] == v2.ESTRATEGIA]
    assert len(registro) == 31 and len(propias) == 14
    # Y cada una dice con qué listas y con qué código de las pruebas se hizo
    huellas = {'mercado': m.huellas[0], **v2.huellas_de_la_validacion(d)}
    assert r['huellas'] == huellas and sorted(huellas) == ['listas', 'mercado', 'pruebas']
    for datos in propias['datos'].map(json.loads):
        assert (datos['huella'], datos['listas'], datos['pruebas']) == tuple(huellas[c] for c in ('mercado', 'listas', 'pruebas'))


def test_validar_exige_contar_todas_las_variantes():
    assert '28 variantes' in _debe_fallar(RuntimeError, _validar, _moneda_al_aire, 0, True)


def test_validar_no_decide_con_cifras_indefinidas():
    # Una cifra indefinida no es una prueba aprobada ni una fallada: algo está mal, y se detiene (B03)
    assert v2.cifras_indefinidas({'a': 1.0, 'b': {'c': math.nan, 'd': {'e': math.inf}}, 'f': 'x', 'g': 3, 'h': (0.1, math.nan),
                                  'i': [{'j': -math.inf}, 2.0], 'k': None}) == ['b, c', 'b, d, e', 'h, 2', 'i, 1, j']
    (original, v2.agitacion), avisos = (v2.agitacion, lambda datos: math.nan), []
    try:
        assert 'agitacion' in _debe_fallar(RuntimeError, _validar, _moneda_al_aire, avisar=avisos.append)
    finally:
        v2.agitacion = original
    # Se detiene en esa prueba, sin anunciar si aprueba o falla
    assert ['1. Costos' in avisos[0], '2. Datos' in avisos[1], len(avisos)] == [True, True, 2]
    # Los dos extremos del intervalo, aunque solo el de abajo decida (B05)
    original = v2.intervalo_diferencia
    for intervalo in [(math.nan, 1.0), (0.1, math.nan)]:
        v2.intervalo_diferencia = lambda *a: {'intervalo': intervalo, 'limite_inferior': 0.1}
        try:
            assert 'diferencia_sharpe_95' in _debe_fallar(RuntimeError, _validar, _moneda_al_aire)
        finally:
            v2.intervalo_diferencia = original


def test_ganar_por_un_redondeo_no_es_ganar():
    # Una cuenta que queda exactamente igual puede dar 0,000000000004 de ganancia (cuarta auditoría, B11)
    casi, gana, pierde = 3.638e-12, 0.01, -0.01
    for x, bien in [(casi, False), (gana, True), (pierde, False)]:
        c = {'costos_por_1_5': x, 'stops_al_minimo': 100.0, 'mezclas_que_ganan': 1_000, 'ganancia': x,
             'rivales': {'a': {'ganancia': 0.0}, 'b': {'ganancia': -5.0}}, 'sensibilidad': {'a': 100.0, 'b': x}}
        assert [bool(v2.APRUEBA_SI[k](c)) for k in (1, 4, 7)] == [bien] * 3, x
        assert v2.APRUEBA_SI[1]({**c, 'costos_por_1_5': 100.0, 'stops_al_minimo': x}) == bien
        assert v2.gana_mas(np.array([x, x]), np.array([0.0, -5.0])).tolist() == [bien, True]
    # Lo mismo con un Sharpe o un porcentaje que solo es redondeo
    for x, bien in [(1e-17, False), (0.001, True), (-0.001, False), (math.nan, False)]:
        assert v2.APRUEBA_SI[2]({'sharpe_hasta_2022': x, 'sharpe_desde_2023': 1.0}) == bien
        assert v2.APRUEBA_SI[2]({'sharpe_hasta_2022': 0.0001, 'sharpe_desde_2023': x}) == bien
        assert v2.APRUEBA_SI[5]({'mensual_limite_inferior': x}) == bien
        assert v2.APRUEBA_SI[6]({'sharpe_corregido': 0.99, 'sharpe_anual': 1 + x, 'sharpe_de_la_suerte': 1.0}) == (x == 0.001)
        assert v2.decidir({1, 2, 3, 8}, 0.5, 0.4, x) == ('mejora demostrada' if bien else 'mejora sin demostrar')
        assert v2.decidir({1, 2, 3, 8}, x, -0.5, 1.0) == ('mejora demostrada' if bien else 'no mejora')
    assert not v2.APRUEBA_SI[6]({'sharpe_corregido': 0.99, 'sharpe_anual': 1 + 1e-12, 'sharpe_de_la_suerte': 1.0})
    assert not v2.APRUEBA_SI[2]({'sharpe_hasta_2022': 1.1e-9, 'sharpe_desde_2023': 0.9e-9})
    # Al dividir dos cifras diminutas, el mismo residuo daba un Sharpe anual de 11 (quinta auditoría, B19)
    horas = pd.date_range('2020-01-01', periods=72, freq='h')
    cuenta = pd.Series(np.r_[np.full(71, 20_000.0), 20_000.000000000004], index=horas)
    assert cuenta.iloc[-1] > 20_000 and v2.sharpe_de(cuenta)[0] == 0 and not v2.sharpe_de(cuenta)[1].any()
    dias = pd.date_range('2020-01-01', '2021-02-28', freq='D')
    normal, residuo, sorteos = np.random.default_rng(1).normal(0, 0.01, len(dias)), np.zeros(len(dias)), v2.sortear_meses(14)
    residuo[[3, 200, 300]] = 1.8e-16, -3e-16, 9e-10
    for otro in (np.zeros(len(dias)), residuo):
        r = v2.intervalo_diferencia(normal, otro, dias, sorteos)
        assert (r['sorteos_quietos'], r['sin_quietos']) == (len(sorteos), None)
        assert v2.suerte_maxima(np.column_stack([normal, otro]), dias, sorteos) == v2.suerte_maxima(
            np.column_stack([normal, np.zeros(len(dias))]), dias, sorteos)
    assert v2.sin_redondeo(np.array([1e-9, -1e-9, 1.1e-9, -1.1e-9, 0.01])).tolist() == [0, 0, 1.1e-9, -1.1e-9, 0.01]
    # Lo indefinido no se convierte en cero: si la cuenta llega a 0, su Sharpe no existe
    assert np.isnan(v2.sin_redondeo(np.array([math.nan, math.inf]))).tolist() == [True, False]
    quebrada = pd.Series(np.r_[np.full(24, 20_000.0), np.zeros(48)], index=horas)
    with np.errstate(invalid='ignore'):
        assert math.isnan(v2.sharpe_de(quebrada)[0])
    # Y un centavo de verdad sí es un movimiento
    assert v2.sharpe_de(cuenta.where(cuenta == 20_000, 20_000.01))[0] > 0


def test_despues_de_un_resultado_no_se_vuelve_a_validar():
    # Cambiar una regla no sumaba otra variante (cuarta auditoría, R4-04), y cambiar lo que compra el motor dejaba fuera de
    # la prueba 6b los rendimientos anteriores (quinta, R5-01). Ahora ninguno de los dos llega a calcularse
    d, original = _pequeno(2), cartera._recorrer
    cambios = {'nada': (cartera, '_recorrer', original), 'un límite': (v2, 'EXIGIDO_AZAR', 0.990),
               'el código': (v2, 'version_completa', lambda f: 'otra')}
    antes = v2.REPETICIONES, v2.REMUESTREOS
    v2.REPETICIONES, v2.REMUESTREOS = 20, 200
    try:
        with tempfile.TemporaryDirectory() as t:
            ruta = Path(t) / 'r.db'
            assert not v2.ya_validada(ruta)
            r = v2.validar(d, lambda _: None, ruta=ruta)[0]
            assert r['variantes'] == contar_intentos(ruta) == 27 and v2.ya_validada(ruta)
            guardado, avisos = leer_registro(ruta), []
            for nombre, (modulo, que, valor) in cambios.items():
                anterior = getattr(modulo, que)
                try:
                    setattr(modulo, que, valor)
                    for datos in (d, replace(d, puestos=np.roll(d.puestos, 1, axis=1))):            # y con otra lista
                        # El motor no llega a correr: aquí fallaría de otra forma
                        cartera._recorrer = lambda *a: 1 / 0
                        _debe_fallar(v2.CorridaRechazadaError, v2.validar, datos, avisos.append, ruta=ruta)
                        cartera._recorrer = original
                finally:
                    setattr(modulo, que, anterior)
            assert not avisos and leer_registro(ruta).equals(guardado)
            # Un registro que solo tiene la ronda 1 sí sirve, y da lo mismo
            v2.retornos_ronda1(d.velas_ronda1, ruta=Path(t) / 'otro.db')
            assert not v2.ya_validada(Path(t) / 'otro.db')
            assert v2.validar(d, lambda _: None, ruta=Path(t) / 'otro.db')[0] == r
    finally:
        v2.REPETICIONES, v2.REMUESTREOS, cartera._recorrer = *antes, original


def test_dos_validaciones_no_comparten_un_registro():
    # Sexta auditoría, B25: dos llamadas directas a validar() pasaban a la vez la revisión inicial, y terminaban las dos
    d, antes = _pequeno(2), (v2.REPETICIONES, v2.REMUESTREOS)
    v2.REPETICIONES, v2.REMUESTREOS = 20, 200
    try:
        with tempfile.TemporaryDirectory() as t:
            ruta, juntas, terminan, rechazadas = Path(t) / 'r.db', threading.Barrier(2), [], []
            original = v2.ya_validada

            def a_la_vez(*x) -> bool:
                hay = original(*x)
                juntas.wait(20)                                 # ninguna sigue hasta que las dos hayan mirado
                return hay

            def validar() -> None:
                try:
                    terminan.append(v2.validar(d, lambda _: None, ruta=ruta)[0])
                except v2.CorridaRechazadaError as e:
                    rechazadas.append(str(e))
            v2.ya_validada = a_la_vez
            try:
                hilos = [threading.Thread(target=validar) for _ in range(2)]
                for h in hilos:
                    h.start()
                for h in hilos:
                    h.join()
            finally:
                v2.ya_validada = original
            assert len(terminan) == len(rechazadas) == 1 and 'ya empezó' in rechazadas[0]
            assert len(leer_registro(ruta)) == 31 and contar_intentos(ruta) == 27
        # Una que se cortó tampoco devuelve su turno: la siguiente usa otra copia del registro. Otra ronda tiene el suyo
        with tempfile.TemporaryDirectory() as t:
            ruta = Path(t) / 'r.db'
            v2.tomar_turno(ruta, 'ronda 2')
            assert not v2.ya_validada(ruta)
            _debe_fallar(v2.CorridaRechazadaError, v2.validar, d, lambda _: None, ruta=ruta)
            v2.tomar_turno(ruta, 'ronda 3')
    finally:
        v2.REPETICIONES, v2.REMUESTREOS = antes


def test_los_rendimientos_de_la_ronda_1_tampoco_llevan_redondeo():
    # Sexta auditoría, B29: se guardaban antes de quitarles el redondeo, y los de la ronda 2, después
    original = v2.sharpe_diario
    try:
        v2.sharpe_diario = lambda capital, inicial: (0.0, np.array([0.01, 5e-10, -2e-9, math.nan]))
        with tempfile.TemporaryDirectory() as t:
            r = v2.retornos_ronda1(_pequeno(2).velas_ronda1, ruta=Path(t) / 'r.db')
    finally:
        v2.sharpe_diario = original
    assert len(r) == 17 and all(np.array_equal(x, [0.01, 0, -2e-9, math.nan], equal_nan=True) for x in r.values())


SECRETO = 'una cifra que nadie debe ver todavía'


def _anotar_de_mentira(ruta: Path, cuantas: int, estrategia: str) -> None:
    """Agrega variantes a un registro sin correr nada."""
    with contextlib.closing(sqlite3.connect(ruta)) as con, con:
        con.execute(registro._TABLA)
        con.executemany(
            'INSERT INTO experimentos (clave, fecha, estrategia, hipotesis, parametros, datos, capital, costos, riesgo, '
            'version_codigo, metricas) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            [(f'{estrategia} {k}', '', estrategia, '', json.dumps({'k': k}), '{"huella": "x"}', 1, '{}', '{}', 'motor:a señal:b', '{}')
             for k in range(cuantas)])


def _validacion_de_mentira(datos, avisar, *, ruta: Path) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    for k in range(1, 9):
        avisar(f'  {k}. {SECRETO}')
    _anotar_de_mentira(ruta, 10, v2.ESTRATEGIA)
    tabla = pd.DataFrame({'principal': [1.0, 2.0]}, index=pd.DatetimeIndex(['2020-01-01 00:00', '2020-01-01 01:00']))
    return {'aprobada': False, 'pruebas': [{'aprobada': True}], 'decision': 'no mejora', 'huellas': {}}, tabla, tabla


@contextlib.contextmanager
def _corrida(validar=_validacion_de_mentira, cargar=lambda: None, variantes: int = 17):
    """correr_ronda2.py con datos, pruebas y registro de mentira.

    Da la carpeta de resultados, el registro, cómo correrlo y lo que muestra.
    """
    nombres = ['CARPETA_RESULTADOS', 'RUTA_REGISTRO', 'cargar_datos', 'validar']
    antes, opciones = [getattr(correr_ronda2, n) for n in nombres], sys.argv
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()) as pantalla:
        carpeta, ruta = Path(t) / 'resultados', Path(t) / 'registro.db'
        if variantes:
            _anotar_de_mentira(ruta, variantes, 'ronda 1')

        def correr(*opciones: str) -> int:
            sys.argv = ['correr_ronda2.py', *(opciones or ['--con-datos-reales'])]
            return correr_ronda2.main()
        try:
            for nombre, valor in zip(nombres, [carpeta, ruta, cargar, validar]):
                setattr(correr_ronda2, nombre, valor)
            yield carpeta, ruta, correr, pantalla
        finally:
            sys.argv = opciones
            for nombre, valor in zip(nombres, antes):
                setattr(correr_ronda2, nombre, valor)


ARCHIVOS = ['ronda2.json', 'ronda2.txt', 'ronda2_curva.csv', 'ronda2_diarios.csv']


def _hay(carpeta: Path) -> list[str]:
    return sorted(r.name for r in carpeta.glob('*'))


def _corridas(ruta: Path) -> list[bool]:
    """Si terminó cada corrida que empezó, según el registro."""
    with contextlib.closing(sqlite3.connect(ruta)) as con:
        try:
            return [a is not None for a, in con.execute('SELECT archivos FROM corridas ORDER BY numero')]
        except sqlite3.OperationalError:                        # todavía no existe la tabla
            return []


def test_las_ocho_pruebas_se_corren_una_sola_vez():
    cargas = []
    with _corrida(cargar=lambda: cargas.append(1)) as (carpeta, ruta, correr, pantalla):
        # Hay que pedirlo con todas sus letras: antes bastaba con --c (quinta auditoría, B17). Y repetir ya no es una opción
        sys.argv = ['correr_ronda2.py']
        assert correr_ronda2.main() == 1
        for opciones in [['--c'], ['--con-datos'], ['--con-datos-reales', '--repetir', 'ronda2', 'motivo']]:
            with contextlib.redirect_stderr(io.StringIO()):
                _debe_fallar(SystemExit, correr, *opciones)
        assert not cargas and _hay(carpeta) == [] and SECRETO not in pantalla.getvalue()
        assert correr_ronda2.corrida_guardada(ruta) is None

        assert correr() == 0 and _hay(carpeta) == ARCHIVOS
        informe = (carpeta / 'ronda2.txt').read_text(encoding='utf-8')
        assert informe.count(SECRETO) == 8 and 'NO APRUEBA LAS OCHO (1 de 8)' in informe and 'BTC Y ETH: NO MEJORA' in informe
        assert pantalla.getvalue().endswith(informe) and pantalla.getvalue().count(SECRETO) == 8
        assert json.loads((carpeta / 'ronda2.json').read_text(encoding='utf-8'))['huellas']['programa'].startswith('correr_una_vez@')
        # Los experimentos pasaron al registro, y los anteriores siguen iguales. También quedó ahí el resultado completo
        assert leer_registro(ruta)['estrategia'].tolist() == ['ronda 1'] * 17 + [v2.ESTRATEGIA] * 10 and contar_intentos(ruta) == 27
        assert leer_registro(ruta)['id'].tolist() == list(range(1, 28))
        guardados = {n: (carpeta / n).read_bytes() for n in ARCHIVOS}
        fecha, archivos = correr_ronda2.corrida_guardada(ruta)
        assert fecha in informe and {n: x.encode('utf-8') for n, x in archivos.items()} == guardados
        assert _corridas(ruta) == [True] and 'no terminaron: 0.' in informe

        # Nunca más: ni siquiera carga los datos
        completo = ruta.read_bytes()
        assert correr() == 1 and f'ya se corrieron el {fecha}, y no se repiten' in pantalla.getvalue()
        # Perder los archivos no la habilita (R5-02). Tampoco los pierde: vuelven a quedar como estaban
        for quedan in [ARCHIVOS[1:], *([n] for n in ARCHIVOS), []]:
            for n in ARCHIVOS:
                (carpeta / n).unlink(missing_ok=True)
            for n in quedan:
                (carpeta / n).write_text('otra cosa', encoding='utf-8')
            assert correr() == 1 and {n: (carpeta / n).read_bytes() for n in _hay(carpeta)} == guardados, quedan
        assert cargas == [1] and ruta.read_bytes() == completo
        # Con un registro viejo en su lugar, basta con que quede un archivo. No lo toca
        for n in ARCHIVOS:
            (carpeta / n).unlink()
        ruta.unlink()
        _anotar_de_mentira(ruta, 17, 'ronda 1')
        for n in [*ARCHIVOS, 'ronda2_vieja.txt']:
            (carpeta / n).write_text('algo', encoding='utf-8')
            assert correr() == 1 and _hay(carpeta) == [n] and (carpeta / n).read_text(encoding='utf-8') == 'algo', n
            (carpeta / n).unlink()
        assert 'Señales: ronda2_vieja.txt' in pantalla.getvalue()
        # Y también con que el registro tenga un solo experimento de esta ronda
        _anotar_de_mentira(ruta, 1, v2.ESTRATEGIA)
        assert correr() == 1 and 'Señales: experimentos de esta ronda' in pantalla.getvalue()
        assert cargas == [1] and pantalla.getvalue().count(SECRETO) == 8


def test_no_se_ve_nada_hasta_que_todo_esta_guardado():
    # Una corrida que se corta no dejó ver nada, así que se puede volver a hacer. Antes mostraba cada prueba al calcularla,
    # y una corrida cortada había que repetirla con permiso (cuarta auditoría, R4-01; quinta, R5-02)
    def cortada(error: type[BaseException]):
        def validar(datos, avisar, *, ruta: Path) -> None:
            _validacion_de_mentira(datos, avisar, ruta=ruta)
            raise error('se cortó')
        return validar

    def no_se_puede_guardar(datos, avisar, *, ruta: Path) -> tuple:
        r, *tablas = _validacion_de_mentira(datos, avisar, ruta=ruta)
        return {**r, 'raro': object()}, *tablas

    def registro_roto(con: sqlite3.Connection, filas: list) -> None:
        original(con, filas)
        if con.isolation_level is None:                         # al pasar las filas al registro de verdad, ya escritas
            raise sqlite3.OperationalError('disk I/O error')
    original = correr_ronda2._agregar
    for falla, error in [({'cargar_datos': lambda: (_ for _ in ()).throw(ValueError('otros datos'))}, ValueError),
                         ({'validar': cortada(RuntimeError)}, RuntimeError), ({'validar': cortada(KeyboardInterrupt)}, KeyboardInterrupt),
                         ({'validar': no_se_puede_guardar}, TypeError), ({'_agregar': registro_roto}, sqlite3.OperationalError)]:
        with _corrida() as (carpeta, ruta, correr, pantalla):
            antes, normales = leer_registro(ruta), {n: getattr(correr_ronda2, n) for n in falla}
            try:
                for n, x in falla.items():
                    setattr(correr_ronda2, n, x)
                _debe_fallar(error, correr)
            finally:
                for n, x in normales.items():
                    setattr(correr_ronda2, n, x)
            assert _hay(carpeta) == [] and leer_registro(ruta).equals(antes) and SECRETO not in pantalla.getvalue(), falla
            assert 'No quedó guardado ni se mostró ningún resultado' in pantalla.getvalue()
            # El registro recuerda que empezó, si alcanzó a tener los datos, y el informe de la siguiente lo dice
            cortadas = 0 if 'cargar_datos' in falla else 1
            assert _corridas(ruta) == [False] * cortadas and correr_ronda2.corrida_guardada(ruta) is None
            assert correr() == 0 and _hay(carpeta) == ARCHIVOS and pantalla.getvalue().count(SECRETO) == 8
            assert _corridas(ruta) == [*[False] * cortadas, True] and f'no terminaron: {cortadas}.' in pantalla.getvalue()
            cuales = json.loads((carpeta / 'ronda2.json').read_text(encoding='utf-8'))['corridas_cortadas']
            assert [sorted(x) for x in cuales] == [['empezo', 'version']] * cortadas

    # Falla justo al guardar el resultado, con los experimentos ya escritos: tampoco se quedan ellos
    with _corrida() as (carpeta, ruta, correr, pantalla):
        def en_el_registro(*ordenes: str) -> None:
            with contextlib.closing(sqlite3.connect(ruta)) as con, con:
                for orden in ordenes:
                    con.execute(orden)
        en_el_registro(correr_ronda2._TABLA_CORRIDAS,
                       "CREATE TRIGGER falla BEFORE UPDATE ON corridas BEGIN SELECT RAISE(ABORT, 'disco'); END")
        _debe_fallar(sqlite3.IntegrityError, correr)
        assert contar_intentos(ruta) == 17 and _hay(carpeta) == [] and SECRETO not in pantalla.getvalue()
        en_el_registro('DROP TRIGGER falla')
        assert correr() == 0 and contar_intentos(ruta) == 27 and _corridas(ruta) == [False, True]

    # Mientras calcula solo dice por dónde va
    vistos = []

    def mirar(datos, avisar, *, ruta: Path) -> tuple:
        salida = _validacion_de_mentira(datos, avisar, ruta=ruta)
        vistos.append(sys.stdout.getvalue())
        return salida
    with _corrida(mirar) as (carpeta, ruta, correr, pantalla):
        assert correr() == 0 and 'prueba 8 de 8, calculada' in vistos[0] and SECRETO not in vistos[0]


def test_lo_que_ya_esta_en_el_registro_no_se_pierde():
    # Si un archivo no se puede escribir, el resultado se muestra igual, y el mismo comando lo vuelve a intentar
    escribir = Path.write_text

    def bloqueado(self: Path, *a, **k) -> int:
        if self.suffix == '.json':
            raise PermissionError('lo está usando otro programa')
        return escribir(self, *a, **k)
    with _corrida() as (carpeta, ruta, correr, pantalla):
        try:
            Path.write_text = bloqueado
            assert correr() == 0 and pantalla.getvalue().count(SECRETO) == 8
            assert 'No se pudo escribir ronda2.json' in pantalla.getvalue().splitlines()[-1]
            assert correr() == 1 and 'No se pudo escribir ronda2.json' in pantalla.getvalue().splitlines()[-1]
        finally:
            Path.write_text = escribir
        assert _hay(carpeta) == ARCHIVOS[1:] and correr() == 1 and _hay(carpeta) == ARCHIVOS
    # Y si se corta justo después de guardar, tampoco se pierde ni se repite
    with _corrida() as (carpeta, ruta, correr, pantalla):
        original, correr_ronda2._escribir = correr_ronda2._escribir, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt)
        try:
            _debe_fallar(KeyboardInterrupt, correr)
        finally:
            correr_ronda2._escribir = original
        assert 'el resultado quedó guardado' in pantalla.getvalue().splitlines()[-1] and _hay(carpeta) == []
        assert contar_intentos(ruta) == 27 and correr() == 1 and _hay(carpeta) == ARCHIVOS


def test_sin_el_registro_del_proyecto_no_se_corren():
    # Con un registro nuevo también salían 27 variantes: no se notaba otra idea ya probada, ni una corrida anterior
    cargas = []
    for variantes in (0, 16, 18):
        with _corrida(cargar=lambda: cargas.append(1), variantes=variantes) as (carpeta, ruta, correr, pantalla):
            assert correr() == 1 and not cargas and _hay(carpeta) == [] and ruta.exists() == (variantes > 0)
            assert (f'tiene {variantes} variantes' if variantes else 'Falta') in pantalla.getvalue()
    # Si son 17 pero una es ajena, se nota al contar. No quedaba guardado nada, pero la corrida se gastaba (quinta, B16)
    def ajena(datos, avisar, *, ruta: Path) -> None:
        _validacion_de_mentira(datos, avisar, ruta=ruta)
        raise RuntimeError('El registro tiene 28 variantes y aquí hay 27')
    with _corrida(ajena) as (carpeta, ruta, correr, pantalla):
        _debe_fallar(RuntimeError, correr)
        correr_ronda2.validar = _validacion_de_mentira
        assert correr() == 0


def test_dos_corridas_a_la_vez_no_pueden_empezar():
    # El ejemplo de la cuarta auditoría (R4-01): las dos veían que no había resultado, y las dos calculaban
    calculos = []

    def validar(datos, avisar, *, ruta: Path) -> tuple:
        calculos.append(1)
        return _validacion_de_mentira(datos, avisar, ruta=ruta)

    def otra_mientras_tanto() -> None:
        hechos, lineas = len(calculos), len(pantalla.getvalue().splitlines())
        assert correr() == 1 and 'otra corrida en marcha' in pantalla.getvalue().splitlines()[lineas] and len(calculos) == hechos
        # Tampoco se puede escribir en el registro, pero sí leerlo
        assert contar_intentos(ruta) == 17
        with contextlib.closing(sqlite3.connect(ruta, timeout=0)) as con:
            assert 'locked' in _debe_fallar(sqlite3.OperationalError, con.execute, 'DELETE FROM experimentos')

    def y_al_calcular(datos, avisar, *, ruta: Path) -> tuple:
        salida = validar(datos, avisar, ruta=ruta)
        otra_mientras_tanto()
        return salida
    # Mientras carga los datos y mientras calcula
    with _corrida(y_al_calcular, otra_mientras_tanto) as (carpeta, ruta, correr, pantalla):
        assert correr() == 0 and calculos == [1] and _hay(carpeta) == ARCHIVOS and _corridas(ruta) == [True]
    # Aunque la otra corra completa justo entre las dos veces que esta aparta el registro
    calculos.clear()
    original, veces = correr_ronda2._apartar, []

    def con_intrusa(registro: sqlite3.Connection, ruta: Path) -> None:
        veces.append(1)
        if len(veces) == 2:
            correr_ronda2._apartar = original
            assert correr() == 0
        original(registro, ruta)
    with _corrida(validar) as (carpeta, ruta, correr, pantalla):
        try:
            correr_ronda2._apartar = con_intrusa
            assert correr() == 1 and calculos == [1] and _corridas(ruta) == [False, True]
        finally:
            correr_ronda2._apartar = original
    # Y con dos hilos que arrancan juntos
    calculos.clear()
    with _corrida(validar, lambda: time.sleep(0.3)) as (carpeta, ruta, correr, pantalla):
        juntas, salidas = threading.Barrier(2), []
        hilos = [threading.Thread(target=lambda: (juntas.wait(10), salidas.append(correr()))) for _ in range(2)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        assert sorted(salidas) == [0, 1] and calculos == [1] and contar_intentos(ruta) == 27


def test_la_corrida_completa_en_pequeno():
    # El programa de verdad, con la validación de verdad, en un mercado inventado y con un registro que ya tiene la ronda 1
    d, antes = _pequeno(2), (v2.REPETICIONES, v2.REMUESTREOS)
    v2.REPETICIONES, v2.REMUESTREOS = 20, 200
    try:
        with _corrida(v2.validar, lambda: d, variantes=0) as (carpeta, ruta, correr, pantalla):
            ronda1 = v2.retornos_ronda1(d.velas_ronda1, ruta=ruta)
            assert contar_intentos(ruta) == 17 == len(ronda1) and correr() == 0
            assert len(leer_registro(ruta)) == 31 and contar_intentos(ruta) == 27 and v2.ya_validada(ruta)
            r = json.loads((carpeta / 'ronda2.json').read_text(encoding='utf-8'))
            directo, curva, diarios = v2.validar(d, lambda _: None, ruta=carpeta / 'otro.db')
            assert r.pop('huellas').items() >= directo.pop('huellas').items() and r.pop('corridas_cortadas') == []
            assert r == json.loads(json.dumps(directo))
            for nombre, tabla in [('curva', curva.resample('1D').last()), ('diarios', diarios)]:
                x = pd.read_csv(carpeta / f'ronda2_{nombre}.csv', index_col=0, parse_dates=True, float_precision='round_trip')
                assert np.array_equal(x, tabla) and x.columns.equals(tabla.columns) and x.index.equals(tabla.index), nombre
            assert [f"{p['numero']}. " in pantalla.getvalue() for p in r['pruebas']] == [True] * 8
            assert correr() == 1
    finally:
        v2.REPETICIONES, v2.REMUESTREOS = antes


def test_registro_de_la_cartera():
    d = _pequeno()
    m, s = d.mercado, d.senales(v2.PRINCIPAL)
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'

        def correr(v: v2.Variante = v2.PRINCIPAL, **k) -> int:
            return correr_experimento_cartera(m, d.senales(v), 'x', 'prueba', v.parametros, riesgo=v.riesgo, ruta=ruta, **k)[1]
        assert [correr(), correr()] == [1, 1], "repetir el mismo experimento lo guardó dos veces"
        assert correr(costos=CostosCartera().por(1.5)) == 2 and correr(desde=100) == 3 and correr(hasta=5000) == 4
        assert contar_intentos(ruta) == 1, "los costos y el período no son ideas nuevas"
        for v in [v2.COMPARACION, *v2.variantes_de_la_prueba_7()]:
            correr(v)
        assert contar_intentos(ruta) == 10
        _debe_fallar(ValueError, correr_experimento_cartera, m, s, 'x', ' ', {}, ruta=ruta)
        # Las pruebas 3, 4 y 8 dependen de la lista completa aunque la cuenta no cambie, y todas dependen de sus
        # límites. Las dos cosas quedan registradas, y ninguna es otra idea (auditoría, H08)
        with tempfile.TemporaryDirectory() as t2:
            otra_lista, numeros, version = replace(d, puestos=np.roll(d.puestos, 1, axis=1)), [], v2.version_completa
            for datos, cambio in [(d, ''), (otra_lista, ''), (d, ''), (d, ', con otro límite')]:
                try:
                    v2.version_completa = lambda funcion: version(funcion) + cambio
                    huellas = v2.huellas_de_la_validacion(datos)
                finally:
                    v2.version_completa = version
                numeros.append(correr_experimento_cartera(m, s, 'x', 'prueba', {}, ruta=Path(t2) / 'r.db', huellas=huellas)[1])
            assert numeros == [1, 2, 1, 3] and contar_intentos(Path(t2) / 'r.db') == 1
        # Si algo de los precios cambia, es otro experimento aunque dé lo mismo, pero no otra idea.
        # La huella redondeada solo cambia si la diferencia es mayor que el redondeo
        otro = Mercado(**{**vars(m), 'huellas': ('0' * 12, m.huellas[1])})
        assert correr_experimento_cartera(otro, s, 'x', 'prueba', v2.PRINCIPAL.parametros, ruta=ruta)[1] == 14
        assert contar_intentos(ruta) == 10
        a, b = (json.loads(leer_registro(ruta)['datos'].iloc[k]) for k in (0, 13))
        assert a['entrada'] != b['entrada'] and a['entrada_redondeada'] == b['entrada_redondeada'] != a['entrada']


def test_el_peso_tambien_identifica_el_experimento():
    d = _pequeno()
    m, s = d.mercado, d.senales(v2.PRINCIPAL)
    with tempfile.TemporaryDirectory() as t:
        ruta = Path(t) / 'r.db'

        def correr(senales: pd.DataFrame, **parametros) -> int:
            return correr_experimento_cartera(m, senales, 'x', 'prueba', parametros, ruta=ruta)[1]
        # Si todas arriesgan lo normal es el mismo experimento de siempre
        assert [correr(s), correr(s.assign(peso=1.0)), correr(s.assign(peso=1))] == [1, 1, 1]
        # Antes de guardar el peso, estas dos chocaban: los mismos datos con otro resultado
        g = np.random.default_rng(0)
        notas = g.uniform(0, 2, len(s))
        assert [correr(s.assign(peso=notas), corta=30), correr(s.assign(peso=notas), corta=30)] == [2, 2]
        assert contar_intentos(ruta) == 2
        assert correr(s.assign(peso=notas[::-1]), corta=30) == 3 and contar_intentos(ruta) == 3
        # Un cambio que es solo redondeo es otro experimento, pero no otra idea
        assert correr(s.assign(peso=notas * (1 + 1e-13)), corta=30) == 4 and contar_intentos(ruta) == 3


def exigir_version_completa(modulo: str, funcion, incluye: set[str] = frozenset()) -> None:
    """Comprueba que version_completa cubra todos los archivos del proyecto que usa un módulo."""
    aqui, original = Path(v2.__file__).resolve().parent, registro._huella_archivos
    # Los archivos que Python abre de verdad, sin fiarse de cómo los busca version_senal
    orden = f"import sys, {modulo}; print(*(getattr(m, '__file__', None) or '' for m in [*sys.modules.values()]), sep='\\n')"
    salida = subprocess.run([sys.executable, '-c', orden], cwd=aqui, capture_output=True, text=True, check=True).stdout
    usados = {r.name for r in map(Path, salida.split('\n')) if r.name and r.resolve().parent == aqui}
    vistos = []
    try:
        registro._huella_archivos = lambda rutas: vistos.extend(r.name for r in rutas) or original(rutas)
        version = v2.version_completa(funcion)
    finally:
        registro._huella_archivos = original
    todos = {'costos.py', 'estrategia.py', 'registro.py', 'cartera.py', f'{modulo}.py', *incluye}
    assert todos <= usados == set(vistos), usados ^ set(vistos)
    assert version == v2.version_completa(funcion)


def test_la_version_cubre_todo_el_codigo_que_se_usa():
    # Cambiar la comisión en costos.py mueve el límite de la prueba 6b, porque ahí se corre de nuevo la ronda 1. Solo se
    # miraban dos archivos, y ese cambio no contaba como otra versión
    for modulo, funcion in [('validacion_ronda2', v2.validar), ('ensayo_ronda2', ensayo_ronda2.ensayar),
                            ('correr_ronda2', correr_ronda2.correr_una_vez)]:
        exigir_version_completa(modulo, funcion)
    # La validación y el ensayo la usan
    assert v2.huellas_de_la_validacion(_pequeno())['pruebas'] == v2.version_completa(v2.validar)


def test_huella_del_mercado():
    x = _azarosa('A', semilla=3)
    inicio, fin = pd.Timestamp('2020-02-01'), pd.Timestamp('2020-04-09 23:00')
    base = armar_mercado(x, inicio, fin).huellas
    assert base == armar_mercado(x, inicio, fin).huellas and base[0] != base[1]
    for campo, exacta, redondeada in [('close', 1e-10, False), ('low', -1e-3, True)]:
        otra = [Moneda(x[0].nombre, x[0].velas.copy(), None)]
        otra[0].velas.iloc[-1, otra[0].velas.columns.get_loc(campo)] += exacta
        nueva = armar_mercado(otra, inicio, fin).huellas
        assert nueva[0] != base[0] and (nueva[1] != base[1]) == redondeada, campo


def test_cargar_lo_que_deja_la_descarga():
    # Tres monedas en el período completo, guardadas como lo hace descarga_ronda2
    g, horas = np.random.default_rng(5), pd.date_range('2019-10-01', v2.FIN, freq='h', name='timestamp')
    ms = []
    for nombre in ['A', 'BTC', 'ETH']:
        cierre = 100 * np.exp(np.cumsum(g.normal(0, 0.008, len(horas))))
        v = pd.DataFrame({'open': np.r_[100, cierre[:-1]], 'close': cierre, 'volumen_usdt': g.uniform(1, 2, len(horas)),
                          'compra_usdt': 1.0, 'n_trades': 5}, index=horas)
        v['high'], v['low'] = v[['open', 'close']].max(axis=1), v[['open', 'close']].min(axis=1)
        ms.append(Moneda(nombre, v[['open', 'high', 'low', 'close', 'volumen_usdt', 'compra_usdt', 'n_trades']], None))
    with tempfile.TemporaryDirectory() as t:
        carpeta = Path(t) / 'ronda2'
        carpeta.mkdir()
        _debe_fallar(FileNotFoundError, v2.cargar_datos, Path(t))
        guardar_monedas(ms, carpeta)
        listas_mensuales(resumir_por_dia(ms), pd.date_range('2020-01-01', '2025-11-01', freq='MS'), 36).to_csv(
            carpeta / 'listas.csv', index=False)
        pd.concat([m.velas.loc['2020-01-01':].assign(ticker=m.nombre, volume=1.0, delta=0.0) for m in ms[1:]]).to_parquet(
            Path(t) / 'velas_1h_diseno.parquet')
        # Solo acepta datos armados con esta misma versión del código
        _debe_fallar(FileNotFoundError, v2.cargar_datos, Path(t))
        def sellar(codigo: str) -> dict[str, str]:
            (carpeta / 'origen.json').write_text(json.dumps({'codigo': codigo}), encoding='utf-8')
            return descarga2.huellas_de_archivos(carpeta)
        def ronda1() -> str:
            x = agregar_indicadores(cargar_velas_diseno(Path(t)))
            return v2.huella_datos(x, x.assign(senal=1))['huella']
        revisados, primera = sellar('otra'), ronda1()
        assert 'otra versión' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados)
        sellar(descarga2.version_datos())
        # Ni archivos distintos de los que se revisaron: cambiados, perdidos o de más
        original = (carpeta / 'listas.csv').read_bytes()
        (carpeta / 'listas.csv').write_bytes(original.replace(b'BTC', b'ETH', 1))
        assert 'listas.csv' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados)
        (carpeta / 'listas.csv').unlink()
        assert 'listas.csv' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados)
        (carpeta / 'listas.csv').write_bytes(original)
        (carpeta / 'velas_02.parquet').write_bytes(b'otro')
        assert 'velas_02' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados)
        (carpeta / 'velas_02.parquet').unlink()
        # Si no se le dice otra cosa, solo acepta los datos reales que se revisaron: ocho archivos con su huella
        mensaje = _debe_fallar(ValueError, v2.cargar_datos, Path(t))
        assert all(n in mensaje for n in v2.DATOS_REVISADOS) and len(v2.DATOS_REVISADOS) == 8
        d = v2.cargar_datos(Path(t), revisados, primera)
        assert d.mercado.monedas == ['A', 'BTC', 'ETH'] and d.mercado.abre.shape == (3, 2161 * 24)
        assert d.puestos.shape == (71, 3) and sorted(d.puestos[0]) == [0, 1, 2] and len(d.mercado.senales) == 5
        assert all(len(d.senales(v)) > 50 for v in [v2.PRINCIPAL, v2.COMPARACION, *v2.variantes_de_la_prueba_7()])
        # La historia de 2019 cuenta: en enero de 2020 ya hay señales y ATR
        assert np.isfinite(d.mercado.atr[:, 0]).all() and len(d.velas_ronda1) == 2 * 2161 * 24
        # Las velas de la ronda 1 también deciden, en la prueba 6b. Cambiar un solo mínimo de BTC, sin tocar ningún cierre,
        # movía el resultado de 15 de sus 17 variantes y nadie lo notaba (cuarta auditoría, R4-02)
        buenas = pd.read_parquet(Path(t) / 'velas_1h_diseno.parquet')
        k = np.flatnonzero((buenas['ticker'] == 'BTC') & (buenas.index == pd.Timestamp('2020-03-13 05:00')))[0]
        for columna in ['open', 'high', 'low', 'close', 'volume', 'n_trades', 'delta']:
            otras = buenas.copy()
            otras.iloc[k, otras.columns.get_loc(columna)] *= 0.5 if columna != 'n_trades' else 3
            if columna == 'delta':
                otras.iloc[k, otras.columns.get_loc(columna)] = 0.25
            otras.to_parquet(Path(t) / 'velas_1h_diseno.parquet')
            assert 'ronda 1' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados, primera), columna
        # Si no se le dice otra cosa, exige las que quedaron en el registro de la ronda 1
        assert 'ronda 1' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados)
        assert v2.cargar_datos.__defaults__ == (v2.CARPETA_DATOS, v2.DATOS_REVISADOS, v2.RONDA1_REVISADA)
        guardadas = leer_registro(Path(__file__).with_name('registro.db')).query('estrategia == "fvg"')['datos'].map(json.loads)
        assert guardadas.map(lambda x: x['huella']).mode().tolist() == [v2.RONDA1_REVISADA]
        # Y las dos rondas deben usar los mismos precios de BTC y ETH
        buenas.assign(close=np.where(buenas['ticker'] == 'ETH', buenas['close'] * 1.0001, buenas['close'])).to_parquet(
            Path(t) / 'velas_1h_diseno.parquet')
        assert 'ETH' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), revisados, ronda1())
        buenas.to_parquet(Path(t) / 'velas_1h_diseno.parquet')
        # Una sola vela del examen final basta para detenerse
        larga = _crudas([1.0] * 24, '2025-12-01')
        guardar_monedas([*ms, Moneda('B', larga, None)], carpeta)
        assert 'examen' in _debe_fallar(ValueError, v2.cargar_datos, Path(t), sellar(descarga2.version_datos()), primera)


# =============================================================================
# 9. EL ENSAYO
# =============================================================================

def test_las_dos_rondas_del_ensayo_usan_las_mismas_velas():
    # Una vela sin operaciones conservaba su precio para la ronda 1 y quedaba plana para la 2 (auditoría, H09)
    velas = ensayo_ronda2.mercado_inventado(200)
    ms = [x for n in ('BTC', 'ETH') for x in separar_monedas(n, velas[n], v2.FIN)]
    ronda1 = ensayo_ronda2._para_ronda1(ms)
    for x in ms:
        a, b = x.velas[x.velas.index >= v2.INICIO], ronda1[ronda1['ticker'] == x.nombre]
        assert (velas[x.nombre]['n_trades'] == 0).sum() > 0 and np.array_equal(a['close'], b['close'])
        assert np.array_equal(a['low'], b['low']) and np.array_equal(a['n_trades'], b['n_trades'])


def test_agitacion_a_mano():
    # Durante la señal cada hora mueve 2, y el resto del tiempo mueve 1: al cuadrado, 4 veces más
    horas = pd.date_range('2020-01-01', periods=24 * 400, freq='h')
    senal = pd.DataFrame({'moneda': [0], 'enciende': [4_000], 'apaga': [4_500], 'puesto': [0]})
    paso = np.where((np.arange(len(horas)) > 4_000) & (np.arange(len(horas)) <= 4_500), 2.0, 1.0)
    abre, atr = np.full((1, len(horas)), 100.0), np.full((1, len(horas)), 3.0)
    m = Mercado(horas, ['A'], abre, abre, abre + paso * np.where(np.arange(len(horas)) % 2, 1, -1), abre > 0, atr,
                np.array([10 ** 9]), {}, ('', ''))
    datos = SimpleNamespace(mercado=m, senales=lambda v: senal, puestos_de=lambda v: np.zeros((14, 1), dtype=int))
    assert math.isclose(v2.agitacion(datos), 4)
    # El movimiento se mide frente al ATR de la compra: con el doble de ATR ese día, la cuarta parte
    atr[0, 4_000] = 6.0
    assert math.isclose(v2.agitacion(datos), 1)
    # Mide el cambio al cuadrado, no la varianza: subir 2 cada hora, sin falta, también cuenta 4 (cuarta auditoría, B12)
    atr[0, 4_000] = 3.0
    m.cierra[0, 4_001:4_501] = 102.0
    assert math.isclose(v2.agitacion(datos), 4)


def test_cuenta_las_posiciones_al_azar_que_no_se_pudieron_vender():
    # Si nadie opera en la última hora, todo lo que cruza el final queda abierto (segunda auditoría, B02)
    d, original = _pequeno(1), v2.REPETICIONES
    try:
        v2.REPETICIONES = 25
        assert v2.calendarios_al_azar(d)[1] == 0
        opera = d.mercado.opera.copy()
        opera[:, -1] = False
        d = replace(d, mercado=Mercado(**{**vars(d.mercado), 'opera': opera}))
        medidas, abiertas = v2.calendarios_al_azar(d)
    finally:
        v2.REPETICIONES = original
    esperadas, meses = 0, mes_de_cada_hora(d.mercado.horas)
    for k in range(25):
        salto = int(np.random.default_rng(k).integers(2160, len(meses) - 2160 + 1))
        r = backtest_cartera(d.mercado, v2.mover_calendario(d.senales(v2.PRINCIPAL), d.puestos, meses, salto))
        esperadas += (r.senales['final'] == ABIERTA).sum()
        assert math.isclose(medidas[k], r.curva['capital'].iloc[-1] - 20_000)
    assert abiertas == esperadas > 25


def test_el_ensayo_de_la_prueba_3_mide_lo_mismo_que_la_validacion():
    # En pequeño: el conteo del ensayo debe ser el que hace validar() con los mismos datos
    d, originales = _pequeno(1), (ensayo_ronda2.armar_datos, ensayo_ronda2.mercado_inventado, v2.REPETICIONES)
    try:
        v2.REPETICIONES = 30
        ensayo_ronda2.armar_datos, ensayo_ronda2.mercado_inventado = lambda velas, completos: d, lambda *a: None
        r = ensayo_ronda2.medir_prueba_3(1)
        ganancia = simular(d.mercado, d.senales(v2.PRINCIPAL))[0][-1] - 20_000
        assert r['azar_superado'] == (ganancia > v2.calendarios_al_azar(d)[0]).sum() and math.isclose(r['ganancia'], ganancia, abs_tol=0.01)
        assert 0 <= r['azar_superado_en_sharpe'] <= 30 and r['agitacion'] > 0
        # Un empate que rompe el redondeo no cuenta como superado, igual que en la validación (B01)
        fijas, v2.calendarios_al_azar = v2.calendarios_al_azar, None
        try:
            ensayo_ronda2.calendarios_al_azar = lambda datos, medir: (np.array([[ganancia - x, 0.0] for x in (1, 1e-12, 0, -1)]), 0)
            assert ensayo_ronda2.medir_prueba_3(1)['azar_superado'] == 1
        finally:
            ensayo_ronda2.calendarios_al_azar = v2.calendarios_al_azar = fijas
    finally:
        ensayo_ronda2.armar_datos, ensayo_ronda2.mercado_inventado, v2.REPETICIONES = originales
    filas = [{'azar_superado': g, 'azar_superado_en_sharpe': s, 'sharpe_anual': 0.5, 'agitacion': a}
             for g, s, a in [(994, 950, 3.0), (995, 949, 3.0), (950, 0, 2.99), (949, 1000, 1.01), (1000, 0, 2.5)]]
    assert ensayo_ronda2.resumir_prueba_3(filas) == {
        'mercados': 5, 'aprueban': 2, 'muy_agitados': 2, 'muy_agitados_que_aprueban': 1, 'aprobaban_con_950': 4,
        'aprobarian_por_sharpe_con_950': 2, 'sharpe_medio': 0.5, 'agitacion_media': 2.5}
    # Las semillas del ensayo no se repiten entre grupos ni con las que se usaron para escoger el límite
    grupos = [*ensayo_ronda2.OCHO_PRUEBAS, *ensayo_ronda2.SOLO_PRUEBA_3, *ensayo_ronda2.CON_VENTAJA]
    assert len(set(grupos)) == 1_200 and not set(grupos) & {*range(200), *range(2500, 2740)}


def test_un_sharpe_que_no_existe_no_es_una_derrota():
    # Sexta auditoría, B27: el ensayo de la prueba 3 lo contaba como un calendario que la estrategia no supera
    d, originales = _pequeno(1), (ensayo_ronda2.armar_datos, ensayo_ronda2.mercado_inventado, ensayo_ronda2.calendarios_al_azar)
    try:
        ensayo_ronda2.armar_datos, ensayo_ronda2.mercado_inventado = lambda velas, completos: d, lambda *a: None
        for azar, bien in [([[1.0, 0.1], [2.0, 0.2]], True), ([[1.0, 0.1], [2.0, math.nan]], False), ([[math.inf, 0.1]], False)]:
            ensayo_ronda2.calendarios_al_azar = lambda datos, medir: (np.array(azar), 0)
            if bien:
                assert ensayo_ronda2.medir_prueba_3(1)['azar_superado_en_sharpe'] in (0, 1, 2)
            else:
                assert 'mercado 1' in _debe_fallar(ValueError, ensayo_ronda2.medir_prueba_3, 1)
    finally:
        ensayo_ronda2.armar_datos, ensayo_ronda2.mercado_inventado, ensayo_ronda2.calendarios_al_azar = originales


def test_el_sharpe_rapido_mira_el_ultimo_dia():
    # Sexta auditoría, B28: saltaba un último día incompleto
    g = np.random.default_rng(3)
    for horas in (24, 25, 47, 48, 240, 251, 263):
        capital = 20_000 + g.normal(0, 30, horas).cumsum()
        if horas > 24:
            normal = v2.sharpe_de(pd.Series(capital, index=pd.date_range('2020-01-01', periods=horas, freq='h')))[0]
            assert math.isclose(ensayo_ronda2.sharpe_rapido(capital), normal, rel_tol=1e-12), horas


class _DeAUno:
    """Como ProcessPoolExecutor, pero corre todo aquí mismo."""
    map = staticmethod(map)

    def __enter__(self) -> _DeAUno:
        return self

    def __exit__(self, *_) -> None:
        pass


def test_el_ensayo_solo_reanuda_los_mercados_que_tocan():
    # Un informe anterior con la semilla 1 repetida pasaba por los mercados 1 y 2 (cuarta auditoría, B13)
    hechos, original = [], ensayo_ronda2.ProcessPoolExecutor

    def medir(semilla: int) -> dict:
        hechos.append(semilla)
        return {'semilla': semilla, 'azar_superado': 0}
    with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
        ruta = Path(t) / 'x.json'

        def correr(previas: list[int], otra_version: bool = False) -> tuple[list[int], list[int]]:
            """(lo que tuvo que calcular, lo que quedó en el informe)"""
            hechos.clear()
            ruta.unlink(missing_ok=True)
            ensayo_ronda2._correr(medir, range(1, 2), len, ruta)
            informe = json.loads(ruta.read_text(encoding='utf-8'))
            informe['mercados'] = [{'semilla': k, 'azar_superado': 9} for k in previas]
            informe['version'] += '!' * otra_version
            ruta.write_text(json.dumps(informe), encoding='utf-8')
            hechos.clear()
            ensayo_ronda2._correr(medir, range(1, 4), len, ruta)
            return list(hechos), [f['semilla'] for f in json.loads(ruta.read_text(encoding='utf-8'))['mercados']]
        try:
            ensayo_ronda2.ProcessPoolExecutor = _DeAUno
            assert correr([1, 2]) == ([3], [1, 2, 3])
            for malas in [[1, 1], [2, 1], [2, 3], [1, 3]]:
                assert correr(malas) == ([1, 2, 3], [1, 2, 3]), malas
            # Los que sobran no se quedan en el archivo (quinta auditoría, B24)
            assert correr([1, 2, 3, 3]) == correr([1, 2, 3, 4, 5]) == ([], [1, 2, 3])
            assert correr([1, 2], otra_version=True) == ([1, 2, 3], [1, 2, 3])
            assert json.loads(ruta.read_text(encoding='utf-8'))['version'] == v2.version_completa(ensayo_ronda2.ensayar)
            # Si se corta justo al escribir, lo que ya estaba sigue entero
            assert correr([1]) == ([2, 3], [1, 2, 3])
            completo, hechos[:] = Path.write_text, []

            def a_medias(self: Path, texto: str, **k) -> None:
                completo(self, texto[:len(texto) // 2], **k)
                raise KeyboardInterrupt
            try:
                Path.write_text = a_medias
                _debe_fallar(KeyboardInterrupt, ensayo_ronda2._correr, medir, range(1, 5), len, ruta)
            finally:
                Path.write_text = completo
            ensayo_ronda2._correr(medir, range(1, 5), len, ruta)
            assert hechos == [4, 4] and len(json.loads(ruta.read_text(encoding='utf-8'))['mercados']) == 4
        finally:
            ensayo_ronda2.ProcessPoolExecutor = original


def test_un_mercado_con_ventaja_si_se_puede_ganar():
    # Con ventaja, la tendencia de los últimos días anuncia la de mañana. Sin ella, no
    seguidas, btc = {}, {}
    for ventaja in (0.0, 0.025, 0.05):
        velas = ensayo_ronda2.mercado_inventado(1, ventaja)
        btc[ventaja] = np.log(velas['BTC']['close'] / velas['BTC']['open'])
        diario = np.log(pd.DataFrame({n: v['close'].resample('1D').last() for n, v in velas.items()}).iloc[:, :40]).diff()
        diario = diario.clip(-1, 1)
        antes, despues = diario.rolling(10).sum().shift(1), diario
        seguidas[ventaja] = antes.stack().corr(despues.stack())
    assert abs(seguidas[0.0]) < 0.02 and seguidas[0.05] > 0.05, seguidas
    # Se suma a cada hora en proporción a su fuerza, y es pequeña frente al azar de esa misma hora
    agregado = btc[0.05] - btc[0.0]
    assert np.allclose(agregado, 2 * (btc[0.025] - btc[0.0])) and 0.03 < agregado.std() / btc[0.0].std() < 0.07


def test_mercado_inventado_no_tiene_ventaja():
    velas = ensayo_ronda2.mercado_inventado(0)
    pares = {k: ensayo_ronda2.mercado_inventado(0)[k] for k in ['BTC']}
    pd.testing.assert_frame_equal(velas['BTC'], pares['BTC'])                   # la misma semilla da lo mismo
    assert len(velas) == 74 and all(v.index[-1] < INICIO_EXAMEN for v in velas.values())
    for v in velas.values():
        assert (v['low'] <= v[['open', 'close']].min(axis=1)).all() and (v['high'] >= v[['open', 'close']].max(axis=1)).all()
    # Ni el cambio de la hora ni comprar tras una subida ganan: la media queda dentro de lo que da el azar
    cambios = pd.DataFrame({n: v['close'] / v['open'] - 1 for n, v in velas.items()}).mean(axis=1)
    assert abs(cambios.mean() / cambios.std() * math.sqrt(len(cambios))) < 3
    tras_subida = cambios[cambios.shift(1) > 0]
    assert abs(tras_subida.mean() / tras_subida.std() * math.sqrt(len(tras_subida))) < 3
    # Ninguna vela se contradice, y las que no tienen operaciones son planas, como las de Binance (R2-01)
    assert all(descarga2.revisar_velas(v)[1].empty for v in velas.values())
    assert sum((v['n_trades'] == 0).sum() for v in velas.values()) > 500
    # Vender en un stop tampoco: después de tocar el nivel, el cierre esperado es ese nivel
    v = velas['BTC']
    nivel = v['open'] * 0.99
    toca = (v['low'] <= nivel) & (v['open'] > nivel)
    despues = (v['close'] / nivel - 1)[toca]
    assert toca.sum() > 1_000 and abs(despues.mean() / despues.std() * math.sqrt(toca.sum())) < 3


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
