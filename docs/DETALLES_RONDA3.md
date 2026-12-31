# Cómo se programó la ronda 3

Las reglas aprobadas están en `HIPOTESIS_RONDA3.md`. Este archivo dice dónde está programada cada una, qué hace el programa en lo que las reglas no describen y cómo se comprobó. Se escribió el 30 de diciembre de 2026, antes de que nadie calculara nada con datos reales.

Es solo la primera etapa: si el modelo ayuda, si la cuenta gana dinero y si supera a la de BTC y ETH. Las ocho pruebas son la segunda. Se programan solo si hacen falta, y ese programa también lo audita ChatGPT.

## Dónde está cada cosa

| Archivo | Qué hace |
| --- | --- |
| `modelo_ronda3.py` | Los siete datos, el aprendizaje de cada mes y las notas |
| `validacion_ronda3.py` | Las cuentas, las comparaciones, la decisión y el informe |
| `correr_ronda3.py` | La única corrida con los datos reales |
| `ensayo_ronda3.py` | Los dos controles con mercados inventados |
| `cartera.py` | El motor de la ronda 2. Ahora recibe también cuánto arriesga cada señal: la columna `peso` |
| `exploracion_ronda3.py` | El programa con que se ensayaron las reglas. Se escribió antes, y el definitivo tiene que dar lo mismo |
| `tests_ronda3.py` | Las pruebas de todo lo anterior |

| Regla | Dónde está |
| --- | --- |
| Los siete datos | `siete_datos` |
| El modelo, el freno, los límites y la nota | `aprender` y `Modelo` |
| Aprender cada mes solo de lo que ya se cerró | `calificar` |
| El riesgo de cada señal | `peso`, y la columna `peso` del motor |
| Las diez variantes | `variantes_del_modelo` |
| Las horas exactas de cada cuenta, y el Sharpe | `rendimientos_de` y `sharpe_anual` |
| Los giros y los repartos en la misma hora | `giros` y `repartos_en_la_hora` |
| Las cuatro condiciones y los tres resultados | `condiciones` y `decidir` |
| La segunda pregunta, sin las ocho pruebas | `segunda_pregunta` |

## El motor

Cada señal puede traer un `peso`: cuántas veces lo normal arriesga. Con 1 da lo mismo que antes, y con 0 no se compra. Todo lo demás es igual: el tope de 1 %, las compras a la misma hora, los costos, los stops y la parada.

- Una señal de peso cero no pide turno: las demás quedan como si no estuviera.
- En el sorteo de la prueba 1 sí recibe su número. Así una nota no cambia la suerte de las demás señales, como pide el anexo.
- Un peso indefinido, infinito o negativo detiene el programa.
- El registro guarda los pesos como parte del experimento. Si todos son 1, es el mismo experimento de siempre.

## Lo que las reglas no describen

Ninguno de estos casos cambia una regla.

| Caso | Qué hace el programa |
| --- | --- |
| Una operación que se vende el día 1 a las 00:00 | No cuenta como cerrada para ese mes. Se conoce a la misma hora en que se aprende, y no antes |
| Una señal que nunca se pudo comprar | No tiene resultado: ni enseña ni entra en la racha |
| Un dato que no se puede calcular y no da infinito | Es un dato que falta: la señal recibe 50 y no enseña. Con la racha se espera a comienzos de 2020. Con otro solo pasaría si una moneda no se moviera nada en un mes, y el informe lo diría |
| El volumen de la descarga, que se guarda con unas siete cifras | Se pasa a los números de siempre antes de sumar. Sumándolo como viene, el redondeo movía 23 de 808 notas, hasta en 0,13 puntos |
| Un giro que empata con las notas del modelo | No cuenta como superado |
| Una señal de BTC o de ETH que no esté en la lista de su mes | No tendría nota para la cuenta de BTC y ETH, y el programa se detiene. Con los datos descargados las dos están siempre en la lista |
| Un mes con menos de 30 monedas en su lista | El programa se detiene |
| La señal de la última hora de noviembre de 2025 | Se califica, pero ya no alcanza a comprarse |

Lo que se informa sin decidir nada, dicho con exactitud:

| Dato | Cómo se calcula |
| --- | --- |
| Riesgo abierto en promedio | Al cierre de cada hora, lo que planeaba perder cada posición abierta cuando se compró, entre el capital de esa hora. Es el promedio de las 34.320 horas, también las que no tienen nada abierto |
| Dinero invertido | El valor de las posiciones entre el capital, con el mismo promedio |
| Horas sin nada abierto | Las que cerraron sin ninguna posición |
| Compras que redujo el tope | Las que arriesgaron menos de lo que pedía su nota, por el tope de 1 % o porque no alcanzaba el efectivo |
| Lo que puso cada mes | La suma de los rendimientos diarios de la cuenta con notas, menos la de la cuenta sin notas |
| Memoria | Los tercios de las señales con que se aprendió cada mes, ordenadas por el pronóstico de ese mismo modelo. Es el promedio de los 47 meses |
| Repartos en la misma hora | A cada señal se le da un número al azar, y las notas se reordenan por hora y por ese número. Son 200 repartos, con la semilla 0 |

## Una sola corrida con los datos reales

La hace `correr_ronda3.py`, con el procedimiento de la ronda 2 (`DETALLES_RONDA2.md`): aparta el registro, calcula en una copia, guarda todo junto en `registro.db` y solo entonces lo muestra. Mientras calcula solo dice por cuál paso va. Después no corre nunca más.

Además, no empieza si:

- Los dos controles de `ensayo_ronda3.py` no pasaron con esta misma versión del código. Cambiar una letra de un archivo obliga a repetirlos.
- El registro no tiene 27 variantes y el resultado de la ronda 2.
- Los datos no son los ocho archivos que ya se revisaron, o las velas de la ronda 1 cambiaron.

Al terminar, el registro debe tener 39 variantes. Si no, no guarda nada.

Deja seis archivos en `resultados/`, y una copia de los seis en `registro.db`:

| Archivo | Qué trae |
| --- | --- |
| `ronda3.txt` | El informe que se lee |
| `ronda3.json` | Las mismas cifras, completas |
| `ronda3_senales.csv` | Cada señal desde enero de 2020: sus siete datos, su resultado, su nota y qué pasó con ella en cada cuenta. Alcanza para repetir el aprendizaje sin las velas |
| `ronda3_meses.csv` | Qué se aprendió cada mes, y cuánto puso ese mes |
| `ronda3_diarios.csv` | Los rendimientos de cada día de las 16 cuentas |
| `ronda3_curva.csv` | El capital de cada día de las cuatro cuentas principales |

Las 16 cuentas son la de 30 monedas con y sin notas, las mismas dos con costos por 1,5, las diez variantes, y la de BTC y ETH con y sin notas. De ahí salen las 12 variantes nuevas. Las que no usan notas ya estaban contadas en la ronda 2.

## Los dos controles

Son los del «Orden de trabajo» de las reglas. Los hace `ensayo_ronda3.py`, solo con mercados inventados.

1. **Da lo mismo que el ensayo.** Pasó el 30 de diciembre de 2026: los 280 mercados, 40 de cada escenario, dan las mismas 23 cifras en los dos programas. El margen es de una milmillonésima, porque suman en otro orden. El detalle está en `resultados/ensayo_ronda3_igual.json`.
2. **Los 800 mercados reservados.** Pasó el mismo día, con la versión `c8ed5d9`, que Kaiser había subido antes a GitHub. En estos mercados los datos no dicen para dónde va el precio, así que una mejora demostrada es un aprobado por suerte. El máximo era 29 en cada grupo.

| 400 mercados de cada grupo | Mejora demostrada | Mejora sin demostrar | No mejora | Pasarían a las ocho pruebas |
| --- | --- | --- | --- | --- |
| No hay tendencias | **16 (4,0 %)** | 216 | 168 | 10 |
| Hay tendencias, pero los datos son de otro mercado | **15 (3,8 %)** | 173 | 212 | 14 |

En los mercados con que se ensayaron las reglas habían sido 5,5 % y 3,8 %. Con el margen de error, la suerte pasa entre 2 y 6 de cada 100 veces en los dos grupos. Hasta las ocho pruebas habrían llegado 10 y 14 de cada 400, cerca de 3 de cada 100: frenar esos casos es su trabajo.

El detalle de cada mercado está en `resultados/ensayo_ronda3_reservados.json`. Las 800 decisiones se recalcularon aparte con las cifras guardadas, y cuatro mercados se rehicieron completos con `rehacer_mercado.py`. Todo coincide.

El programa no toca los reservados si el primer control no pasó con esa misma versión del código. Si una auditoría obliga a cambiar algo, los dos controles se repiten con los mismos mercados. La corrida anterior de los reservados no se borra: la nueva queda en otro archivo, con un número (acuerdo del 30 de diciembre de 2026, en `DECISIONES.md`).

## Cómo se comprobó

- **El motor, antes y después.** En 1.551 cuentas al azar, con y sin pesos, el motor nuevo y el anterior dan exactamente lo mismo. Las 14 cuentas de la ronda 2 se rehicieron con los datos reales, en una copia del registro: las 14 son idénticas, hasta el último decimal, y el registro sigue en 27 variantes.
- **Segundas versiones.** Los siete datos, las notas, cada operación sola y las cuentas completas están escritos dos veces, la segunda siguiendo solo las reglas. Una prueba rehace así la primera etapa en un mercado inventado: cada cifra que decide, cada una que solo se informa y las tablas. Para que no tarde usa pocos giros. `rehacer_mercado.py` los hace todos, en el mercado que se le pida.
- **Sin futuro.** Cambiar todos los precios y los volúmenes desde una hora de julio de 2023 no cambia ningún dato ni ninguna nota anterior, con los números principales ni con los de las diez variantes. Tampoco la cuenta de 30 monedas ni la de BTC y ETH.
- **Errores plantados.** Se plantaron 182, de a uno, en el modelo, la decisión, la corrida única, los controles, el motor y las correcciones de la ronda 2. Las pruebas los notan todos. En el primer intento se escaparon cinco, y por eso se agregaron pruebas. De los 72 del programa de ensayo se notan 71: el otro es la desviación muestral al ajustar los datos, que no cambia ninguna nota.
- **Con otras versiones.** Las pruebas de las rondas 2 y 3 también pasan con pandas 2.2.3 y sin numba.
- **Ensayo general.** `correr_ronda3.py` se corrió completo tres veces con la descarga de Kaiser y con precios y volúmenes inventados: las mismas monedas, fechas, listas y horas sin operaciones. Las tres terminaron bien, y las tres se rehicieron por otro camino, señal por señal y día por día, con el mismo resultado. No dice nada del resultado real.
- **Cortes al azar.** Se corrió 600 veces con cuentas de mentira, y cada vez se mató en un momento cualquiera. En 376 no había terminado de guardar. Siempre quedó todo o nada, y nunca se vio un resultado sin guardar. También se lanzaron seis copias a la vez, diez veces: siempre calculó una sola.

## Si se llega a las ocho pruebas

No están programadas. Dos cosas ya están listas para ese momento:

- `mover_calendario`, el de la prueba 3, lleva cada nota con su señal cuando el calendario cambia de orden.
- El sorteo de la prueba 1 cuenta todas las señales, también las de nota cero.
