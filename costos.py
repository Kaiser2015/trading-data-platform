"""
costos.py — Módulo 8: lo que cuesta cada operación.

Dos costos en cada ejecución, tanto al comprar como al vender:

  - Comisión: la cobra Binance sobre el valor operado.
  - Deslizamiento: el precio que se consigue es un poco peor que el que se ve.
    Se compra algo más caro y se vende algo más barato.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Costos:
    """Costos por ejecución, como fracción (0.001 = 0,10 %).

    Attributes:
        comision: fracción del valor operado que cobra Binance.
        deslizamiento: fracción en la que empeora el precio.
        stop_al_minimo: si es True, toda salida por stop se vende al mínimo de
            la vela. Es el peor caso posible, y sirve para medir cuánto depende
            un resultado de haber vendido justo en el stop: con velas de 1 hora
            no se sabe si el precio saltó por debajo sin dejar vender.
    """
    comision: float = 0.0010
    deslizamiento: float = 0.0005
    stop_al_minimo: bool = False

    def __post_init__(self) -> None:
        if not (0 <= self.comision < 1 and 0 <= self.deslizamiento < 1):
            raise ValueError(f"Los costos deben ser fracciones entre 0 y 1: {self}")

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
        return Costos(self.comision * factor, self.deslizamiento * factor, self.stop_al_minimo)
