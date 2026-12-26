# Cómo se programó la ronda 2

Las reglas aprobadas están en `HIPOTESIS_RONDA2.md` y no se tocaron. Este archivo dice dónde está programada cada una y qué hace el programa en los casos que las reglas no describen. Se escribió el 25 de diciembre de 2026, antes de descargar los datos y de ver cualquier resultado.

## Dónde está cada cosa

| Archivo | Qué hace |
| --- | --- |
| `descarga_ronda2.py` | Baja las velas de todos los pares y las verifica. No pide ningún mes desde diciembre de 2025 |
| `monedas.py` | Separa las monedas que usaron el mismo nombre y elige la lista de cada mes |
| `cartera.py` | El motor de una sola cuenta, y su puerta al registro: `correr_experimento_cartera` |
| `validacion_ronda2.py` | Las ocho pruebas y la decisión frente a BTC y ETH |
| `ensayo_ronda2.py` | Las ocho pruebas en 200 mercados inventados |
| `tests_ronda2.py` | 75 pruebas de todo lo anterior |

La señal es la misma función de la ronda 1, `estrategias.tendencia`, sin cambios. Los módulos de la ronda 1 tampoco cambiaron.

## Casos que las reglas no describen

Ninguno cambia una regla. Cuando había que escoger, se escogió lo que hacía la ronda 1 o lo que perjudica a la estrategia.

| Caso | Qué hace el programa |
| --- | --- |
| Salto de más de 5 veces "de una vela a la siguiente" | Compara la apertura de una vela con el cierre de la anterior. Una subida dentro de una misma vela no cuenta |
| La moneda no opera en la hora en que toca comprar | La señal espera a la primera hora con operaciones, si sigue encendida. Tiene un solo turno: si entonces no queda riesgo o efectivo, se pierde |
| No se puede calcular un stop válido | La señal se pierde |
| Un stop salta en la misma hora en que otra señal compra | La compra va primero, en la apertura. El riesgo que libera el stop sirve desde la hora siguiente |
| Primera hora de una cuenta | No compra ni vende. Una señal que se enciende en esa hora sí vale, y compra en la siguiente |
| Final de los datos | Lo que siga abierto se valora al último precio, sin venderlo |
| Mezclas al azar de la prueba 1 | La suerte se fija por señal. Con la misma semilla, una señal tiene siempre el mismo destino |
| Prueba 3: señal de una moneda que murió | Dura hasta la muerte de esa moneda |
| Prueba 3: un mes con menos monedas que el puesto de la señal | Pasa a la última de la lista |
| Prueba 4: una moneda sin operaciones en la primera hora del mes | El rival la compra o la vende a su último precio. Eso lo favorece |
| Prueba 8: una moneda que dejó de operar durante el mes | Cuenta con su último precio |
| Velas imposibles en los archivos de Binance | Quedan como horas sin operaciones, y la descarga informa cuántas hubo |

## Cómo se comprobó

- **Segunda versión.** El motor se escribió dos veces, la segunda siguiendo solo las reglas. Las dos coinciden, señal por señal, en 400 mercados al azar.
- **Contra la ronda 1.** Con una sola moneda y todo el riesgo para ella, el motor nuevo repite al anterior. También repite los dos resultados ya conocidos de la ronda 1: BTC termina en 14.121,33 USDT, con la parada del 27 de octubre de 2022, y ETH en 19.606,57.
- **Sin futuro.** Cambiar los precios desde una hora cualquiera no cambia nada de lo anterior. Tampoco cambian la lista, la señal ni el ATR al borrar lo que viene después.
- **Tres cálculos de la ganancia.** La cuenta, el portafolio del Mes 1 y la suma hora a hora dan lo mismo.
- **Cifras repetidas.** Un test recalcula por otro camino las cifras de las ocho pruebas.
- **Errores plantados.** Se introdujeron 95 errores en el código, de a uno. Las pruebas dejaron pasar seis en los primeros intentos, entre ellos uno que miraba un día del futuro al elegir la lista. Se agregaron pruebas, y ahora detectan los 95.

## El ensayo

El 25 de diciembre de 2026 se corrieron las ocho pruebas completas en 200 mercados inventados, con el mismo código que usará los datos reales. Cada uno tiene 74 monedas durante seis años. Se mueven juntas, con una correlación media de entre 0,6 y 0,7, pasan por épocas tranquilas y violentas, nacen y mueren. El precio sube o baja sin que nada anterior ayude a saberlo, así que ninguna regla puede ganar.

| Prueba | Mercados que la aprueban, de 200 |
| --- | --- |
| 1. Costos | 72 |
| 2. Datos nuevos | 19 |
| 3. Contra el azar | 27 |
| 4. Contra comprar y mantener | 39 |
| 5. Intervalo de confianza | 4 |
| 6. Corrección por intentos | 0 |
| 7. Sensibilidad | 62 |
| 8. Tipo de mercado | 131 |
| **Las ocho** | **0** |

El máximo acordado era 10, así que las pruebas pasan el ensayo. Frente a BTC y ETH, 6 mercados quedaron en *mejora sin demostrar* y ninguno en *mejora demostrada*. El detalle de cada mercado está en `resultados/ensayo_ronda2.json`.

**En mercados que suben.** Como comprobación extra se corrieron 60 mercados donde todas las monedas suben 50 % al año, sin que la regla sepa cuándo. Ninguno aprobó las ocho pruebas, y 3 quedaron en *mejora sin demostrar*. Se hizo con un programa aparte, que no quedó en el proyecto.

### La prueba 3 es más fácil de lo que dicen las reglas

La aprueban 27 de 200 mercados sin ventaja, un 13,5 %. Las reglas decían 6 de cada 100. Esa cifra salió de una simulación más sencilla, sin épocas violentas.

La causa: la tendencia compra cuando el mercado se agita, y el ATR de la compra todavía no lo refleja. En 12 de estos mercados, la varianza del precio frente al ATR de la compra fue 2,3 veces mayor durante las señales reales que en el calendario corrido. Así, el azar con el que se compara queda demasiado tranquilo.

No se cambió ningún límite. Ninguna decisión depende solo de esta prueba: el nivel intermedio dejó pasar 6 de 200 mercados, y las ocho pruebas juntas, ninguno. Para que la prueba 3 sola dejara pasar 5 de cada 100, habría que exigir unas 995 versiones superadas y no 950. ChatGPT debe opinar sobre esto antes de que haya un resultado.

## Lo que no se puede comprobar

- Que el archivo de Binance conserve todas las monedas que retiró. Conserva cientos de pares retirados, pero nadie publica la lista completa.
- Que los precios de monedas pequeñas se hubieran podido conseguir con 0,10 % de deslizamiento.
