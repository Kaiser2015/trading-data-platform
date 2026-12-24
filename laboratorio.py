"""
laboratorio.py — Corre el motor de la etapa 2 sobre los datos reales de diseño.

Usa la señal de ejemplo del Mes 1 (precio contra VWAP y pendiente de la SMA20)
para comprobar que el motor funciona. NO es una de las dos estrategias de la
etapa 3, y su resultado no decide nada. Igual queda en el registro, porque la
regla es que todo experimento se registra.

Uso:
    python laboratorio.py
"""
from __future__ import annotations

import sys

import pandas as pd

from analytics import agregar_indicadores
from descarga import cargar_velas_diseno
from estrategia import conciliar_realista, generar_senales, solo_comprado
from registro import contar_intentos, correr_experimento

NOMBRES = {
    'retorno_total_pct': 'retorno %', 'retorno_buyhold_pct': 'comprar y mantener %',
    'max_drawdown_pct': 'caída máxima %', 'max_drawdown_bh_pct': 'caída máx. comprar y mantener %',
    'sharpe_anual': 'Sharpe anual', 'num_operaciones': 'operaciones',
    'ganancia_media': 'ganancia media por operación (USDT)', 'profit_factor': 'profit factor',
    'win_rate_pct': 'operaciones ganadoras %', 'salidas_por_stop': 'salidas por stop',
    'tiempo_comprado_pct': 'tiempo comprado %', 'comision_total': 'comisiones (USDT)',
    'capital_final': 'capital final (USDT)', 'posicion_abierta': 'quedó comprado',
    'detenido_el': 'detenido por caída el',
}


def senal_de_ejemplo(df: pd.DataFrame) -> pd.DataFrame:
    """La señal del Mes 1, sin ventas en corto."""
    return solo_comprado(generar_senales(df))


def main() -> int:
    try:
        velas = agregar_indicadores(cargar_velas_diseno())
    except FileNotFoundError:
        print("No encuentro los datos. Corre primero `python descarga.py`.")
        return 1
    r, numero = correr_experimento(
        velas, estrategia='ejemplo_mes1', parametros={}, generar=senal_de_ejemplo,
        hipotesis='Ninguna ventaja esperada: solo comprueba que el motor funciona con datos reales.')

    print(f"Experimento #{numero}: señal de ejemplo del Mes 1, con costos y riesgo")
    print(f"Datos: {velas.index.min()} a {velas.index.max()}\n")
    tabla = r.metricas.rename(columns=NOMBRES).T
    print(tabla.map(lambda x: f'{x:,.2f}' if isinstance(x, float) else x).to_string())

    c = conciliar_realista(r)
    print("\nLa ganancia, calculada por tres caminos:")
    print(c.map(lambda x: f'{x:,.6f}' if isinstance(x, float) else x).to_string())
    bien = bool(c['coinciden'].all())
    print("  -> COINCIDEN" if bien else "  -> ¡NO COINCIDEN! Pásale esto a Claude")
    print(f"\nVariantes probadas hasta hoy: {contar_intentos()}")
    return 0 if bien else 1


if __name__ == '__main__':
    sys.exit(main())
