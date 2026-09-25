"""
modelos.py — Módulo 2: instrumentos, posiciones y portafolio orientados a eventos.

A diferencia del backtest vectorizado (toda la historia de una vez), aquí el
estado evoluciona fill a fill, como en un sistema de ejecución en vivo. Es la
semilla del Execution Layer de la arquitectura del plan.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


class FillInvalidoError(Exception):
    """Se lanza cuando un fill tiene qty == 0 o precio <= 0."""


@dataclass(frozen=True)
class Instrumento:
    """Ficha inmutable de un activo operable.

    Attributes:
        symbol: identificador del activo (ej. 'BTC').
        tick_size: movimiento mínimo de precio.
        qty_decimals: decimales permitidos en la cantidad.
    """
    symbol: str
    tick_size: float
    qty_decimals: int


class Posicion:
    """Posición en un solo activo: cantidad, precio promedio y P&L realizado.

    Convención de signo: qty > 0 es long, qty < 0 es short, qty == 0 es flat.

    Attributes:
        qty: cantidad con signo.
        precio_promedio: precio promedio de entrada de la posición abierta
            (0.0 cuando está flat).
        pnl_realizado: ganancia o pérdida acumulada de las partes ya cerradas.
    """

    def __init__(self) -> None:
        self.qty: float = 0.0
        self.precio_promedio: float = 0.0
        self.pnl_realizado: float = 0.0

    def aplicar_fill(self, qty_fill: float, precio: float) -> None:
        """Actualiza la posición con un fill.

        Tres casos, según el signo del fill respecto a la posición:
          - Aumentar (mismo signo, o desde flat): se repondera el precio promedio.
          - Reducir sin cruzar el cero: se realiza P&L por la parte cerrada;
            el precio promedio no cambia.
          - Cruzar el cero (flip): se cierra todo, realizando P&L, y el
            sobrante abre la posición contraria al precio del fill.

        Args:
            qty_fill: cantidad con signo (+ compra, - venta).
            precio: precio de ejecución.

        Raises:
            FillInvalidoError: si qty_fill == 0 o precio <= 0. En ese caso la
                posición no se modifica.
        """
        if qty_fill == 0 or precio <= 0:
            raise FillInvalidoError(f"qty={qty_fill}, precio={precio}")

        if (qty_fill * self.qty > 0) or (self.qty == 0):
            # Aumentar: promedio ponderado (vale igual para long y short)
            self.precio_promedio = ((self.qty * self.precio_promedio + qty_fill * precio)
                                    / (self.qty + qty_fill))
        elif abs(qty_fill) <= abs(self.qty):
            # Reducir: lo cerrado es -qty_fill, con el signo de la posición
            self.pnl_realizado += -qty_fill * (precio - self.precio_promedio)
        else:
            # Flip: se cierra toda la posición y el sobrante abre al precio del fill
            self.pnl_realizado += self.qty * (precio - self.precio_promedio)
            self.precio_promedio = precio

        self.qty += qty_fill
        if self.qty == 0:
            self.precio_promedio = 0.0
        logger.info("Fill: %+.4f @ %.2f | qty=%.4f avg=%.2f",
                    qty_fill, precio, self.qty, self.precio_promedio)

    def pnl_no_realizado(self, precio_actual: float) -> float:
        """P&L que se realizaría si la posición se cerrara a precio_actual.

        qty * (precio_actual - precio_promedio) funciona para long y short sin
        condicionales: el signo de qty invierte el resultado en los shorts.
        """
        return self.qty * (precio_actual - self.precio_promedio)


class Portafolio:
    """Conjunto de posiciones (una por activo) más el efectivo.

    Convención de cash: cada fill hace cash -= qty * precio. Comprar gasta
    efectivo; vender, o abrir un short, lo ingresa. Con esta convención se
    cumple equity - cash_inicial == P&L realizado + no realizado de todas las
    posiciones (ver tests.test_invariante_equity_pnl).

    Attributes:
        cash: efectivo disponible.
        posiciones: una Posicion por símbolo.
    """

    def __init__(self, cash_inicial: float) -> None:
        self.cash: float = cash_inicial
        self.posiciones: dict[str, Posicion] = {}

    def procesar_fill(self, symbol: str, qty: float, precio: float) -> None:
        """Aplica un fill a la posición del activo y actualiza el cash.

        Crea la posición si el activo es nuevo.

        Args:
            symbol: activo del fill.
            qty: cantidad con signo (+ compra, - venta).
            precio: precio de ejecución.

        Raises:
            FillInvalidoError: si qty == 0 o precio <= 0. En ese caso el
                portafolio queda intacto (ni cash ni posiciones cambian).
        """
        posicion = self.posiciones.get(symbol, Posicion())
        posicion.aplicar_fill(qty, precio)       # valida antes de tocar el estado
        self.posiciones[symbol] = posicion
        self.cash -= qty * precio

    def equity(self, precios_actuales: dict[str, float]) -> float:
        """Valor total del portafolio: cash + suma de qty * precio de cada posición.

        Args:
            precios_actuales: precio actual por activo. Los precios de activos
                sin posición abierta se ignoran.

        Returns:
            Equity total.

        Raises:
            KeyError: si falta el precio de una posición abierta. Es preferible
                fallar que retornar un equity incorrecto en silencio.
        """
        total = self.cash
        for symbol, posicion in self.posiciones.items():
            if posicion.qty == 0:
                continue
            if symbol not in precios_actuales:
                raise KeyError(f"Falta precio para posición abierta: {symbol}")
            total += posicion.qty * precios_actuales[symbol]
        return total