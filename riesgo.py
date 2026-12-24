"""
riesgo.py — Módulo 9: cuánto comprar y cuándo detener todo.

Tres límites:

  1. Por operación: si el precio toca la salida de emergencia (stop), se pierde
     como máximo un porcentaje fijo del capital, con los costos incluidos.
  2. Sin dinero prestado: una compra nunca gasta más que el efectivo disponible.
  3. Total: si el capital cae demasiado desde su punto más alto, se vende y no
     se vuelve a operar.

El límite 1 tiene una excepción que ningún cálculo evita: si el precio salta
por debajo del stop de una vela a otra, se vende más abajo y se pierde más.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from costos import Costos

# Los decimales se guardan con un error diminuto: 100.05 - 0.12 da
# 99.92999999999999 y no 99.93. Sin margen, un precio que toca el límite exacto
# puede pasar de largo. Este margen es mucho menor que el paso mínimo de precio
# de Binance (0,01 USDT sobre 126.000 es 0,00000008).
MARGEN = 1e-9


@dataclass(frozen=True)
class Riesgo:
    """Límites de riesgo, como fracción (0.01 = 1 %).

    Attributes:
        por_operacion: pérdida máxima planeada en cada operación.
        multiplo_atr: distancia del stop al precio de entrada, en veces el ATR.
        caida_maxima: caída desde el máximo del capital que detiene el sistema.
            Mínimo 0.001 (0,1 %): por debajo, el costo de una sola compra ya
            detendría todo, y el margen de redondeo podría hacerlo sin pérdidas.
    """
    por_operacion: float = 0.01
    multiplo_atr: float = 2.0
    caida_maxima: float = 0.15

    def __post_init__(self) -> None:
        if not (0 < self.por_operacion <= 1 and self.multiplo_atr > 0 and 0.001 <= self.caida_maxima <= 1):
            raise ValueError(f"Límites de riesgo inválidos: {self}")


def calcular_compra(capital: float, efectivo: float, precio: float, atr: float,
                    costos: Costos, riesgo: Riesgo) -> tuple[float, float]:
    """Decide cuánto comprar y dónde poner el stop.

    La pérdida por unidad es lo que se paga al entrar menos lo que se recibe
    al salir en el stop, con deslizamiento y comisión en las dos puntas:

        pago   = entrada * (1 + comision)
        recibo = stop * (1 - deslizamiento) * (1 - comision)
        cantidad = capital * por_operacion / (pago - recibo)

    Args:
        capital: valor total de la cuenta (efectivo + posición).
        efectivo: dinero disponible.
        precio: precio de mercado, sin deslizamiento.
        atr: ATR de la última vela cerrada.

    Returns:
        (cantidad, stop). La cantidad es 0 si no se puede calcular una compra
        válida: ATR inexistente o cero, un stop en cero o menos, o un stop que
        no queda por debajo del mercado. Esto último pasa cuando el ATR es menor
        que el deslizamiento: la compra se cerraría en el acto y perdería más
        de lo planeado.
    """
    if not (math.isfinite(atr) and atr > 0) or capital <= 0 or efectivo <= 0:
        return 0.0, math.nan
    entrada = costos.precio_compra(precio)
    stop = entrada - riesgo.multiplo_atr * atr
    if stop <= 0 or alcanza(precio, stop):
        return 0.0, math.nan

    pago = entrada * (1 + costos.comision)
    recibo = costos.precio_venta(stop) * (1 - costos.comision)
    por_riesgo = capital * riesgo.por_operacion / (pago - recibo)
    por_efectivo = efectivo / pago
    return min(por_riesgo, por_efectivo), stop


def alcanza(valor: float, limite: float) -> bool:
    """True si `valor` bajó hasta `limite` o más, sin que lo engañe el redondeo."""
    return valor <= limite or math.isclose(valor, limite, rel_tol=MARGEN)


def debe_detenerse(capital: float, maximo: float, riesgo: Riesgo) -> bool:
    """True si el capital cayó hasta el límite desde su punto más alto."""
    return alcanza(capital, maximo * (1 - riesgo.caida_maxima))
