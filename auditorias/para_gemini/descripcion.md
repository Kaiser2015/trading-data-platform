# Descripción del cálculo que debes repetir

Tienes las velas de 1 hora de BTC y ETH de enero a junio de 2020, en `velas_2020.csv`. Escribe un backtest que siga estas reglas al pie de la letra. Si una regla es ambigua, pregunta antes de seguir.

Usa VectorBT si permite todas las reglas. Si alguna no se puede expresar, usa un bucle simple de Python que recorra las velas en orden.

## 1. Datos

Columnas: `fecha` (inicio de la vela, UTC), `activo`, `apertura`, `maximo`, `minimo`, `cierre`, `volumen`, `num_operaciones`.

Faltan algunas horas. Antes de calcular nada, complétalas en cada activo:

- `apertura`, `maximo`, `minimo` y `cierre` iguales al último `cierre` conocido.
- `volumen` y `num_operaciones` en 0.

Cada activo se calcula por separado, con su propia cuenta de 10.000 USDT.

## 2. Indicadores

Se calculan con las velas ya completadas. `t` es la vela actual y `t-1` la anterior.

- **Rango verdadero:** el mayor de `maximo - minimo`, `|maximo - cierre(t-1)|` y `|minimo - cierre(t-1)|`. En la primera vela es `maximo - minimo`.
- **ATR:** promedio simple del rango verdadero de las últimas 14 velas. No existe antes de la vela 14.
- **SMA20:** promedio simple del cierre de las últimas 20 velas.
- **VWAP del día:** suma de `(maximo + minimo + cierre) / 3 * volumen` dividida entre la suma de `volumen`, desde las 00:00 UTC del mismo día hasta la vela actual, incluida. Si el volumen acumulado es 0, no existe.

## 3. Señal

La señal de la vela `t` vale 1 si se cumplen las dos condiciones, y 0 en cualquier otro caso:

- `cierre(t)` es mayor que el VWAP del día en `t`.
- La SMA20 subió: `SMA20(t) > SMA20(t-1)`. Para evitar errores de redondeo, compruébalo como `cierre(t) > cierre(t-20)`, que es lo mismo. Se necesitan 21 velas.

Si falta algún indicador, la señal es 0.

## 4. Costos

- **Deslizamiento de 0,05 %:** se compra a `precio * 1.0005` y se vende a `precio * 0.9995`.
- **Comisión de 0,10 %** en cada compra y en cada venta, sobre `cantidad * precio de ejecución` (el precio ya con deslizamiento).

## 5. Qué pasa en cada vela

En la primera vela no se opera. En cada vela siguiente, en este orden:

**Paso A, desbloqueo.** Si la señal de `t-1` es 0, se levanta el bloqueo del paso D. Esto ocurre aunque la vela `t` no tenga operaciones.

**Paso B, velas sin mercado.** Si `num_operaciones(t)` es 0, no se compra ni se vende. Se pasa directo al paso E.

**Paso C, apertura.**

- Si hay posición y la señal de `t-1` es 0, se vende todo a la apertura de `t`. Motivo: `señal`.
- Si hay posición y el sistema está detenido (paso E), se vende todo a la apertura de `t`. Motivo: `parada`. Si coinciden los dos casos, el motivo es `parada`.
- Si no hay posición, la señal de `t-1` es 1, no hay bloqueo y el sistema no está detenido, se compra a la apertura de `t`. Motivo: `señal`. Si el ATR de `t-1` no existe o es 0, no se compra.

Tamaño de la compra, con el ATR de `t-1`:

```text
entrada  = apertura(t) * 1.0005
stop     = entrada - 2 * ATR(t-1)
pago     = entrada * 1.001
recibo   = stop * 0.9995 * 0.999
cantidad = el menor entre:
             efectivo * 0.01 / (pago - recibo)
             efectivo / pago
```

La cantidad no se redondea. Si el stop queda en 0 o menos, o si no queda por debajo de `apertura(t)`, no se compra. El stop queda fijo hasta que se cierra la posición.

**Paso D, stop.** Si hay posición, incluso si se compró en esta misma vela, y `minimo(t) <= stop`:

- Se vende todo. El precio de mercado es el menor entre `apertura(t)` y `stop`, y sobre ese precio se aplica el deslizamiento. Motivo: `stop`.
- Queda bloqueada la compra hasta que el paso A la desbloquee.

**Paso E, cierre.** Se calcula `capital(t) = efectivo + cantidad * cierre(t)`. Si es menor o igual que el 85 % del capital más alto alcanzado hasta ese momento, incluidos los 10.000 iniciales, el sistema queda detenido para siempre.

Una posición abierta al final no se vende: se valora al último cierre.

**Margen de redondeo.** En las comparaciones `minimo(t) <= stop`, `capital <= 85 % del máximo` y `apertura(t) <= stop`, dos números que difieren en menos de una parte en mil millones se consideran iguales.

## 6. Casos límite

El archivo `casos_limite.csv` tiene diez casos cortos. Cada uno empieza con una cuenta nueva y usa las mismas reglas de las secciones 4 y 5, con estas diferencias:

- El ATR y la señal ya vienen dados en las columnas `atr` y `senal`. No calcules indicadores ni completes horas.
- `capital_inicial` reemplaza los 10.000 USDT, y `riesgo_por_operacion` reemplaza el `0.01` del tamaño de la compra.
- `vela` es el orden dentro del caso, desde 1.
- En la vela 1 no se opera, igual que en `velas_2020.csv`. Solo aporta la señal y el ATR que se usan en la vela 2.

Los casos 1, 4 y 6 solo salen bien si aplicas el margen de redondeo de la sección 5.

## 7. Qué entregar

1. El código completo.
2. Por activo: número de compras, número de ventas por cada motivo, capital final, comisión total, caída máxima al cierre y fecha en que se detuvo.
3. Un archivo `resultado_gemini.csv` con una fila por ejecución y estas columnas: `activo`, `fecha`, `lado` (compra o venta), `motivo`, `cantidad` (negativa en las ventas), `precio` (con deslizamiento) y `comision`. Usa todos los decimales, sin redondear.
4. Un archivo `casos_limite_gemini.csv` con una fila por ejecución de los casos límite y estas columnas: `caso`, `vela`, `lado`, `motivo`, `cantidad`, `precio`, `comision` y `capital_final`. En `capital_final` repite el capital del caso tras la última vela. Si un caso no tiene ejecuciones, pon una fila con `lado` igual a `ninguna`, las demás columnas en 0 y su `capital_final`.
