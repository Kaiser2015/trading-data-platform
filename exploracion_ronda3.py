"""
exploracion_ronda3.py — Cómo se ensayaron las reglas propuestas para la ronda 3.

Repite la tabla «Qué tan bien decide» de docs/HIPOTESIS_RONDA3.md. Solo usa
mercados inventados: no lee datos/ ni escribe en registro.db.

No es el programa de la ronda 3. Ese se escribe cuando Kaiser apruebe las
reglas, con sus pruebas, y tendrá que dar lo mismo que este.

Uso (con numba; sin él funciona igual, mucho más lento):
    python exploracion_ronda3.py mucho 4      cuatro mercados de un escenario
    python exploracion_ronda3.py              los cinco escenarios (cerca de una hora y media)
"""
from __future__ import annotations

import inspect
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

import cartera
from cartera import CostosCartera, Mercado, RiesgoCartera, armar_mercado, mes_de_cada_hora, senales_en_lista, tabla_de_puestos
from descarga import lista_meses
from descarga_ronda2 import PRIMER_MES, PRIMERA_LISTA, ULTIMO_MES
from ensayo_ronda2 import DESDE_EL_INICIO, NACEN, _ondas, mercado_inventado
from monedas import GRANDES, HORA, listas_mensuales, resumir_por_dia, separar_monedas
from validacion_ronda2 import FIN, INICIO, intervalo_diferencia, sortear_meses

try:
    from numba import njit as compilar
except ImportError:                         # funciona igual, pero cada mercado tarda varios minutos
    def compilar(funcion):
        return funcion

# Lo que proponen las reglas
PRINCIPAL = {'corta': 30, 'larga': 90, 'racha': 20, 'freno': 300, 'tope': 5}
VARIANTES = [{'corta': 24}, {'corta': 36}, {'larga': 72}, {'larga': 108}, {'racha': 16}, {'racha': 24}, {'freno': 240},
             {'freno': 360}, {'tope': 4}, {'tope': 6}]
MESES_PARA_APRENDER = 24                    # 2020 y 2021
GIROS_EXIGIDOS = 0.975
MERCADOS = range(70_000, 70_200)            # no se usaron para escoger nada

# Cada escenario: fuerza de las tendencias, de qué depende y si los datos se cambian de señal
ESCENARIOS = {'sin tendencias': (0.0, None, False), 'cambiados': (0.027, 1.0, True), 'épocas': (0.035, 'épocas', False),
              'algo': (0.032, 0.5, False), 'mucho': (0.027, 1.0, False)}
CARPETA = Path(__file__).with_name('resultados')


# =============================================================================
# LOS MERCADOS
# =============================================================================

class Fuerza(np.ndarray):
    """Una fuerza distinta por moneda y por hora. mercado_inventado pregunta si hay alguna, y con un arreglo no se podría."""

    def __bool__(self) -> bool:
        return True


def inventar(semilla: int, fuerza: float, depende_de: str | float | None) -> tuple[dict[str, pd.DataFrame], np.ndarray | None]:
    """Un mercado y, si lo hay, el dato visible del que depende la fuerza de sus tendencias (una fila por moneda y un valor por día).

    Con 'épocas', la fuerza es igual para todas las monedas y cambia despacio, con
    una memoria de 120 días. Con un número, la fuerza de cada moneda sigue un dato
    con memoria de 60 días, mitad común y mitad propio. El número dice cuánto.
    """
    dias = len(pd.date_range(pd.Timestamp(PRIMER_MES), FIN, freq=HORA)) // 24
    if depende_de is None:
        return mercado_inventado(semilla, fuerza), None
    if depende_de == 'épocas':
        g = np.random.default_rng([semilla, 555])
        por_dia, dato = np.clip(1 + 0.9 * _ondas(g, dias + 1, 1, 120, 1.0), 0, None), None
    else:
        g = np.random.default_rng([semilla, 556])
        dato = 0.707 * _ondas(g, dias + 1, 1, 60, 1.0) + 0.707 * _ondas(g, dias + 1, DESDE_EL_INICIO + NACEN, 60, 1.0)
        por_dia = np.clip(1 + depende_de * dato, 0, None)
    return mercado_inventado(semilla, (fuerza * por_dia)[:, np.arange(dias * 24) // 24].view(Fuerza)), dato


def preparar(velas: dict[str, pd.DataFrame]) -> tuple[Mercado, np.ndarray, pd.DataFrame, np.ndarray]:
    """(mercado, lista de cada mes, señales de la lista, USDT movidos en cada hora)."""
    monedas = [x for nombre, v in velas.items() for x in separar_monedas(nombre, v, FIN)]
    meses = [pd.Timestamp(x) for x in lista_meses(PRIMERA_LISTA, ULTIMO_MES)]
    listas = listas_mensuales(resumir_por_dia(monedas), meses, 30)
    usadas = [x for x in monedas if x.nombre in set(listas['moneda']) | set(GRANDES)]
    m = armar_mercado(usadas, INICIO, FIN, [(480, 240)])
    puestos = tabla_de_puestos(m, listas)
    volumen = np.array([x.velas['volumen_usdt'].reindex(m.horas).fillna(0).to_numpy() for x in usadas])
    return m, puestos, senales_en_lista(m, (480, 240), puestos), volumen


# =============================================================================
# LA CUENTA, CON UN RIESGO POR SEÑAL
# =============================================================================

def _motor_con_pesos():
    """El motor de la ronda 2 con una sola expresión cambiada: el riesgo de cada compra se multiplica por su peso."""
    codigo = inspect.getsource(cartera._recorrer).replace('@compilar\n', '')
    for antes, despues in [('antes * por_operacion', 'antes * por_operacion * peso[e]'),
                           ('comision, desde, hasta):', 'comision, desde, hasta, peso):')]:
        assert codigo.count(antes) == 1
        codigo = codigo.replace(antes, despues)
    nombres = dict(vars(cartera))
    exec(codigo, nombres)
    return compilar(nombres['_recorrer'])


_MOTOR = _motor_con_pesos()


def cuenta(m: Mercado, s: pd.DataFrame, peso: np.ndarray, costos: CostosCartera = CostosCartera(),
           riesgo: RiesgoCartera = RiesgoCartera(), desde: int = 0) -> tuple:
    """Como cartera.simular, pero cada señal arriesga su peso por lo normal. Con peso cero no se compra."""
    s, peso = s[peso > 1e-9], peso[peso > 1e-9]
    return _MOTOR(m.abre, m.minimo, m.cierra, m.opera, m.atr, m.muere, costos.deslizamiento(m.monedas),
                  *(s[c].to_numpy(np.int64) for c in ('moneda', 'enciende', 'apaga')), np.zeros(len(s), dtype=bool), 20_000.0,
                  riesgo.por_operacion, riesgo.total, riesgo.multiplo_atr, riesgo.caida_maxima, costos.comision, desde,
                  len(m.horas), peso)


def diarios(capital: np.ndarray) -> np.ndarray:
    cierres = np.r_[20_000, capital[23::24]]
    return cierres[1:] / cierres[:-1] - 1


def sharpe(capital: np.ndarray) -> float:
    x = diarios(capital)
    return float(x.mean() / x.std(ddof=1) * 365 ** 0.5) if x.any() else 0.0


def resultados(m: Mercado, s: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Hora de venta y resultado de cada señal (ganancia entre lo que arriesgaba), como si se operara sola."""
    sola = RiesgoCartera(por_operacion=1e-9, total=1.0, caida_maxima=1.0)       # tan pequeña que ninguna le quita espacio a otra
    _, _, _, venta, _, cantidad, riesgo, _, pagado, recibido, comisiones, _ = cuenta(m, s, np.ones(len(s)), riesgo=sola)
    ganancia = cantidad * (np.nan_to_num(recibido) - np.nan_to_num(pagado)) - comisiones
    return venta, np.where(venta >= 0, ganancia / np.where(riesgo > 0, riesgo, 1), np.nan)


# =============================================================================
# LOS SIETE DATOS Y LAS NOTAS
# =============================================================================

def siete_datos(m: Mercado, puestos: np.ndarray, s: pd.DataFrame, volumen: np.ndarray, venta: np.ndarray, resultado: np.ndarray,
                corta: int, larga: int, racha: int, tope: float, **_) -> np.ndarray:
    """Una fila por señal y una columna por dato, en el orden de las reglas. Solo mira lo que se sabe al encenderse."""
    log_cierre, acumulado = np.log(m.cierra), np.cumsum(volumen, axis=1)
    nace = np.argmax(np.isfinite(log_cierre), axis=1)
    encendida = np.zeros((len(m.monedas), len(m.horas)), dtype=bool)
    for x in m.senales[(480, 240)].itertuples():
        encendida[x.moneda, x.enciende:x.apaga] = True
    lista_del_mes = [fila[fila >= 0] for fila in puestos]
    meses, btc = mes_de_cada_hora(m.horas), m.monedas.index('BTC')
    cierre_op = np.where(venta >= 0, venta, np.iinfo(np.int64).max)
    orden = np.argsort(cierre_op, kind='stable')
    cerradas, pasados = cierre_op[orden], np.clip(resultado[orden], -2, tope)

    def impulso(k: int, t: int, dias: int) -> float:
        dias = min(dias, (t - nace[k]) // 24)
        ventana = min(corta, dias)
        if dias < 20:
            return np.nan
        cambios = np.diff(log_cierre[k, t - 24 * np.arange(ventana + 1)])
        return (log_cierre[k, t] - log_cierre[k, t - 24 * dias]) / (cambios.std(ddof=1) * dias ** 0.5)

    filas = []
    for k, t in zip(s['moneda'], s['enciende']):
        dias = (t - nace[k]) // 24
        atr = m.atr[k, t - 24 * np.arange(min(larga, dias))] / m.cierra[k, t - 24 * np.arange(min(larga, dias))]
        tramos = -np.diff(acumulado[k, t - 24 * np.arange(min(corta, dias - 1) + 2)]) if dias > 15 else np.array([np.nan] * 2)
        cuantas = np.searchsorted(cerradas, t)
        filas.append([impulso(k, t, corta), impulso(k, t, larga), impulso(btc, t, corta),
                      encendida[lista_del_mes[meses[t]], t].mean(),
                      np.log(atr[0] / np.nanmedian(atr)) if dias >= 20 and atr[0] > 0 else np.nan,
                      np.log((tramos[0] + 1) / (np.median(tramos[1:]) + 1)),
                      np.nanmean(pasados[max(0, cuantas - racha):cuantas]) if cuantas >= 5 else np.nan])
    return np.array(filas)


def poner_notas(datos: np.ndarray, resultado: np.ndarray, venta: np.ndarray, enciende: np.ndarray, meses: np.ndarray,
                freno: float, tope: float, **_) -> np.ndarray:
    """Nota de 0 a 1 de cada señal. Cada mes aprende otra vez, solo de operaciones que ya se cerraron.

    `meses` es la primera hora de cada mes, y al final el número de horas.
    """
    completa, y = ~np.isnan(datos).any(axis=1), np.clip(resultado, -2, tope)
    nota = np.full(len(y), 0.5)
    for a, b in zip(meses[MESES_PARA_APRENDER:-1], meses[MESES_PARA_APRENDER + 1:]):
        aprende = completa & (venta >= 0) & (venta < a)
        califica = completa & (enciende >= a) & (enciende < b)
        media, desviacion = datos[aprende].mean(axis=0), datos[aprende].std(axis=0) + 1e-9
        z, nuevas = (np.clip((datos[f] - media) / desviacion, -3, 3) for f in (aprende, califica))
        puntos = np.linalg.solve(z.T @ z + freno * np.eye(z.shape[1]), z.T @ (y[aprende] - y[aprende].mean()))
        nota[califica] = np.searchsorted(np.sort(z @ puntos), nuevas @ puntos) / len(z)
    return nota


# =============================================================================
# LA DECISIÓN
# =============================================================================

def ensayar(escenario: str, semilla: int) -> dict:
    """Aplica las reglas completas a un mercado inventado."""
    fuerza, depende_de, cambiados = ESCENARIOS[escenario]
    velas, visible = inventar(semilla, fuerza, depende_de)
    m, puestos, s, volumen = preparar(velas)
    venta, resultado = resultados(m, s)
    enciende, horas = s['enciende'].to_numpy(), mes_de_cada_hora(m.horas)
    meses = np.r_[np.flatnonzero(np.diff(horas, prepend=-1)), len(m.horas)]
    desde = meses[MESES_PARA_APRENDER]
    examen = np.flatnonzero(enciende >= desde)
    if visible is not None:                                     # el dato que sí sirve ocupa el lugar del volumen
        filas = [GRANDES.index(n) if n in GRANDES else int(n[1:]) for n in (m.monedas[k].split('.')[0] for k in s['moneda'])]
        visible = visible[filas, (enciende + int((INICIO - pd.Timestamp(PRIMER_MES)) / HORA)) // 24]
    corrido = int(np.random.default_rng([semilla, 9]).integers(len(s) // 5, 4 * len(s) // 5))

    def pesos(cambio: dict) -> np.ndarray:
        """Una nota de 0,5 arriesga lo normal, y una de 1, el doble. Antes de 2022 no se opera."""
        numeros = PRINCIPAL | cambio
        datos = siete_datos(m, puestos, s, volumen, venta, resultado, **numeros)
        if visible is not None:
            datos[:, 5] = visible
        if cambiados:
            datos = np.roll(datos, corrido, axis=0)
        x = np.zeros(len(s))
        x[examen] = 2 * poner_notas(datos, resultado, venta, enciende, meses, **numeros)[examen]
        return x

    def corre(peso: np.ndarray, costos: CostosCartera = CostosCartera()) -> np.ndarray:
        return cuenta(m, s, peso, costos, desde=desde)[0]
    normal, con_notas, caros = np.where(enciende >= desde, 1.0, 0.0), pesos({}), CostosCartera().por(1.5)
    base, nueva = corre(normal), corre(con_notas)
    giros = []
    for k in range(int(np.ceil(len(examen) * 0.05)), int(len(examen) * 0.95) + 1):
        girada = np.zeros(len(s))
        girada[examen] = np.roll(con_notas[examen], k)
        giros.append(sharpe(nueva) > sharpe(corre(girada)))
    sorteos = sortear_meses(len(meses) - 1 - MESES_PARA_APRENDER)
    intervalo = intervalo_diferencia(diarios(nueva), diarios(base), m.horas[desde::24], sorteos)
    r = {'escenario': escenario, 'semilla': semilla, 'sharpe_sin_notas': sharpe(base), 'mejora': sharpe(nueva) - sharpe(base),
         'limite_inferior': intervalo['limite_inferior'], 'giros_superados': float(np.mean(giros)),
         'mejora_con_costos': sharpe(corre(con_notas, caros)) - sharpe(corre(normal, caros)),
         'variantes_que_mejoran': sum(sharpe(corre(pesos(v))) > sharpe(base) for v in VARIANTES), 'senales': len(examen)}
    demostrada = (r['limite_inferior'] > 0 and r['giros_superados'] >= GIROS_EXIGIDOS and r['mejora_con_costos'] > 0
                  and r['variantes_que_mejoran'] == len(VARIANTES))
    decision = 'no mejora' if r['mejora'] <= 0 else 'mejora demostrada' if demostrada else 'mejora sin demostrar'
    return {k: round(x, 4) if isinstance(x, float) else x for k, x in r.items()} | {'decision': decision}


def main() -> int:
    elegidos = sys.argv[1:2] or list(ESCENARIOS)
    semillas = MERCADOS[:int(sys.argv[2])] if len(sys.argv) > 2 else MERCADOS
    filas = []
    with ProcessPoolExecutor() as grupo:
        for escenario in elegidos:
            filas += grupo.map(partial(ensayar, escenario), semillas)
            cuenta_ = pd.Series([f['decision'] for f in filas if f['escenario'] == escenario]).value_counts().to_dict()
            print(f"{escenario}: {cuenta_}", flush=True)
    if len(sys.argv) == 1:
        texto = ',\n'.join(json.dumps(f, ensure_ascii=False) for f in filas)
        (CARPETA / 'exploracion_ronda3.json').write_text(f'[\n{texto}\n]\n', encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
