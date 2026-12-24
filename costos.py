"""
costos.py — Módulo 8: lo que cuesta cada operación.

Dos costos en cada ejecución, tanto al comprar como al vender:

  - Comisión: la cobra Binance sobre el valor operado.
  - Deslizamiento: el precio que se consigue es un poco peor que el que se ve.
    Se compra algo más caro y se vende algo más barato.
"""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Costos:
    """Costos por ejecución, como fracción (0.001 = 0,10 %).

    Attributes:
        comision: fracción del valor operado que cobra Binance.
        deslizamiento: fracción en la que empeora el precio.
        prob_stop_al_minimo: probabilidad de que una salida por stop se venda al
            mínimo de la vela y no en el stop. 0 = nunca, 1 = siempre, 0.5 = se
            decide al azar en cada una. Sirve para medir cuánto depende un
            resultado de haber vendido justo en el stop: con velas de 1 hora no
            se sabe si el precio saltó por debajo sin dejar vender.
        semilla: fija el azar de prob_stop_al_minimo, para poder repetirlo.

    Ojo: 1 NO es el peor resultado posible. Cada venta cambia el tamaño de las
    compras siguientes y el momento de la parada, así que una mezcla puede
    terminar peor. Por eso hay que probar muchas semillas con 0.5.
    """
    comision: float = 0.0010
    deslizamiento: float = 0.0005
    prob_stop_al_minimo: float = 0.0
    semilla: int = 0

    def __post_init__(self) -> None:
        if not (0 <= self.comision < 1 and 0 <= self.deslizamiento < 1):
            raise ValueError(f"Los costos deben ser fracciones entre 0 y 1: {self}")
        if not 0 <= self.prob_stop_al_minimo <= 1:
            raise ValueError(f"prob_stop_al_minimo debe estar entre 0 y 1: {self}")

    def precio_compra(self, precio: float) -> float:
        """Precio que realmente se paga: peor (más alto) que el del mercado."""
        return precio * (1 + self.deslizamiento)

    def precio_venta(self, precio: float) -> float:
        """Precio que realmente se recibe: peor (más bajo) que el del mercado."""
        return precio * (1 - self.deslizamiento)

    def cobrar(self, cantidad: float, precio: float) -> float:
        """Comisión de una ejecución. `precio` ya incluye el deslizamiento."""
        return abs(cantidad) * precio * self.comision

    def por(self, factor: float) -> Costos:
        """Los mismos costos multiplicados (1.5 = 50 % más caros), para la prueba de la etapa 3."""
        return replace(self, comision=self.comision * factor, deslizamiento=self.deslizamiento * factor)
