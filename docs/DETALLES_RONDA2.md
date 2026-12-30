# Cómo se programó la ronda 2

Las reglas aprobadas están en `HIPOTESIS_RONDA2.md`. Este archivo dice dónde está programada cada una y qué hace el programa en los casos que las reglas no describen. Se escribió el 25 de diciembre de 2026 y se corrigió el 26 y el 27, tras las cinco auditorías de ChatGPT, antes de que nadie viera un resultado con datos reales. Después de verlo solo se agregó y se cumplió «Antes de usar otra vez este código».

## Dónde está cada cosa

| Archivo | Qué hace |
| --- | --- |
| `descarga_ronda2.py` | Baja las velas de todos los pares y las verifica. No pide ningún mes desde diciembre de 2025 |
| `monedas.py` | Separa las monedas que usaron el mismo nombre y elige la lista de cada mes |
| `cartera.py` | El motor de una sola cuenta, y su puerta al registro: `correr_experimento_cartera` |
| `validacion_ronda2.py` | Las ocho pruebas y la decisión frente a BTC y ETH |
| `correr_ronda2.py` | La única corrida de las ocho pruebas con los datos reales |
| `ensayo_ronda2.py` | Las ocho pruebas en 200 mercados inventados, y la prueba 3 sola en otros 1.000 |
| `tests_ronda2.py` | 123 pruebas de todo lo anterior |

La señal es la misma función de la ronda 1, `estrategias.tendencia`, sin cambios. Los módulos de la ronda 1 tampoco cambiaron.

## Casos que las reglas no describen

Ninguno cambia una regla. Cuando había que escoger, se buscó lo que hacía la ronda 1 o lo que perjudica a la estrategia. Las auditorías encontraron tres casos que podían favorecerla, dos del rival de la prueba 4 y el de las velas que se contradicen, y se corrigieron.

| Caso | Qué hace el programa |
| --- | --- |
| Salto de más de 5 veces "de una vela a la siguiente" | Compara la apertura de una vela con el cierre de la anterior. Una subida dentro de una misma vela no cuenta |
| Un valor que cae justo en un límite | Vale lo que dice la regla, sin que lo mueva el redondeo. Una subida de exactamente 5 % es un mes lateral |
| La moneda no opera en la hora en que toca comprar | La señal espera a la primera hora con operaciones, si sigue encendida. Tiene un solo turno: si entonces no queda riesgo o efectivo, se pierde |
| No se puede calcular un stop válido | La señal se pierde |
| Un stop salta en la misma hora en que otra señal compra | La compra va primero, en la apertura. El riesgo que libera el stop sirve desde la hora siguiente |
| Tope de 1 % | Se revisa antes de cada compra. Si después la cuenta baja, lo ya arriesgado puede pasar un poco del 1 % del capital nuevo. Mientras no quede espacio, no se compra |
| Primera hora de una cuenta | No compra ni vende. Una señal que se enciende en esa hora sí vale, y compra en la siguiente. Las anteriores quedan en el informe como `anterior` |
| Final de los datos | Lo que siga abierto se valora al último precio, sin venderlo |
| Un mes en que ninguna moneda cumple | El programa se detiene: habría que decidir qué hacer antes de seguir |
| Mezclas al azar de la prueba 1 | La suerte se fija por señal. Con la misma semilla, una señal tiene siempre el mismo destino |
| Prueba 3: señal de una moneda que murió | Dura hasta la muerte de esa moneda |
| Prueba 3: una señal corrida cruza el final | Se vende en la apertura de la última hora, con comisión y deslizamiento. Si en esa hora la moneda no opera, queda abierta a su último precio, y la validación informa cuántas son. Con los datos descargados son cero |
| Prueba 3: un mes con menos monedas que el puesto de la señal | El programa se detiene. Con los datos descargados no pasa: todos los meses tienen 36 |
| Prueba 4: una moneda no opera en la primera hora del mes | El rival ajusta las demás, y repite el ajuste en la primera hora en que esa moneda vuelva a operar. No mira si va a volver. Con los datos descargados no pasa: todas las de la lista de 30 operan en la primera hora de cada mes |
| Prueba 4: el rival tiene una moneda que dejó de operar | La conserva a su último precio hasta el final, como dicen las reglas. Sigue contando como dinero invertido: ocupa parte de la proporción fija, y las demás se reparten lo que queda |
| Prueba 8: una moneda que dejó de operar durante el mes | Cuenta con su último precio |
| Velas que se contradicen en los archivos de Binance | Una sola detiene la descarga, y no queda nada que se pueda validar. Solo se quitan las copias idénticas en todo |
| Una cifra de las pruebas queda indefinida | La validación se detiene: no aprueba ni descarta nada |
| Una cuenta no se movió en todo un período | Su Sharpe vale 0, y en la comparación con BTC y ETH decide el cálculo más exigente. Es una regla aprobada: está al final de `HIPOTESIS_RONDA2.md` |
| Una ganancia que solo es redondeo, como 0,000000000004 USDT | No es ganar. Una ganancia cuenta si pasa de 0,00002 USDT, y un Sharpe o un porcentaje, si pasa de 0,000000001. El mismo margen se aplica al rendimiento de cada día antes de calcular un Sharpe: si no lo pasa, vale cero |
| Una cuenta gana casi lo mismo todos los días | Si su desviación no pasa de una millonésima de su media, cuenta como cero: no tiene Sharpe y la validación se detiene. Es un margen escogido a propósito. En los ensayos no se ha dado ni una vez |
| Prueba 3: semillas que dan el mismo corrimiento | Cuentan las dos. Las 1.000 semillas dan 990 corrimientos distintos, y las reglas fijan las semillas |
| Después de ver el resultado se cambia un límite, el motor, las listas o cualquier otra cosa | Las ocho pruebas no corren otra vez. Está en la sección siguiente |

### Qué es una vela que se contradice

- Un precio vacío, infinito, cero o negativo; o un máximo o un mínimo que no encajan con los demás precios.
- Dos versiones distintas de la misma hora, o una hora que no es exacta.
- Un volumen negativo o infinito, o un volumen comprador mayor que el total.
- Un número de operaciones que no es un entero desde cero.
- Operaciones sin volumen.
- Cero operaciones, pero con volumen o con un precio distinto del cierre anterior. Estas son las más importantes, porque el programa las reemplaza por una hora plana y podrían esconder un stop.

Todo se revisa en cada corrida de la descarga, también lo que ya estaba guardado.

El orden en que vienen las filas de un archivo de Binance no importa: cada una trae su hora, y el programa las ordena. En cambio, una vela en desorden en lo ya guardado sí detiene todo, porque se guardó ordenado.

### Una sola corrida con los datos reales

La hace `correr_ronda2.py`, así:

1. Aparta `registro.db` y comprueba que las ocho pruebas no se hayan corrido ya. Mientras calcula, ningún otro programa puede empezar otra corrida ni escribir en el registro. Si este se corta, el sistema suelta el registro solo.
2. Hace las cuentas en una copia temporal del registro. En la pantalla solo dice por cuál prueba va.
3. Guarda juntos, en `registro.db`, el resultado completo y sus experimentos. SQLite los guarda todos o ninguno.
4. Solo entonces escribe los archivos en `resultados/` y muestra el resultado.

Así, una corrida que se corta antes del paso 3 no dejó ver nada, y se puede volver a hacer. Aun así queda anotada: el registro guarda cuándo empezó y con qué versión del código, y el informe de la que termine dice cuántas se cortaron antes.

Después del paso 3 no corre nunca más, aunque cambie el código o se pierdan los archivos: los vuelve a escribir tal como quedaron. No hay ninguna opción para repetirla. `validar()` también se niega si el registro ya tiene experimentos de esta ronda, así que cambiar una regla no permite volver a probar.

**Si algún día hiciera falta otra validación,** por ejemplo porque aparece un error, sería otra decisión de Kaiser y otro programa, con su auditoría. Tendría que contar una variante más en la prueba 6a y sumar a la 6b los rendimientos de la anterior. Esos rendimientos, día por día y de las 27 variantes, quedan guardados con el resultado (`ronda2_diarios.csv`).

**Hasta dónde protege.** Esto evita descuidos. Ningún programa puede impedir que alguien lo cambie, use otro registro u otra copia de la carpeta, borre a la vez los resultados y el registro, o abra la copia temporal de una corrida cortada. Por eso Claude la corre en un solo lugar, y entrega juntos los resultados y `registro.db`.

### Cómo ajusta el rival de la prueba 4

Una cuenta puede tener invertida su proporción fija del capital, y nada más. En cada ajuste:

1. Lo que no opera en esa hora no se toca, y su valor ocupa parte de la proporción.
2. Las monedas de la lista que sí operan quedan todas iguales. A cada una le toca la proporción dividida entre todas las de la lista, o menos si lo que no se puede vender no deja para tanto.
3. Lo demás es efectivo. Ahí espera también la parte de una moneda de la lista que no se puede comprar todavía.

Por ejemplo, si quiere invertir el 30 % de 20.000 USDT y ya tiene 2.000 en una moneda que dejó de operar, le quedan 4.000 para repartir entre las de la lista.

Las 1.001 proporciones se calculan juntas, pero cada una es una cuenta aparte: da lo mismo sola que acompañada.

## Cómo se comprobó

- **Segunda versión.** El motor se escribió dos veces, la segunda siguiendo solo las reglas. Las dos coinciden, señal por señal, en 400 mercados al azar.
- **Contra la ronda 1.** Con una sola moneda y todo el riesgo para ella, el motor nuevo repite al anterior. También repite los dos resultados ya conocidos de la ronda 1, y se volvió a comprobar tras las correcciones: BTC termina en 14.121,33 USDT, con la parada del 27 de octubre de 2022, y ETH en 19.606,57.
- **Sin futuro.** Cambiar los precios desde una hora cualquiera no cambia nada de lo anterior, ni en la cuenta ni en el rival de la prueba 4. Tampoco cambian la lista, la señal ni el ATR al borrar lo que viene después.
- **Tres cálculos de la ganancia.** La cuenta, el portafolio del Mes 1 y la suma hora a hora dan lo mismo.
- **El rival, por tres caminos.** Está escrito dos veces, y la segunda no usa fórmulas: prueba cantidades, hace las cuentas de cada compra y venta, y se queda con la mayor que cumple la regla. Aparte, una prueba comprueba la regla misma en 40.000 ajustes al azar, sin usar ninguna de las dos versiones.
- **Cifras repetidas.** Un test recalcula por otro camino las cifras de las ocho pruebas.
- **Errores plantados.** Se introdujeron 281 errores en el código, de a uno, y las pruebas los detectan todos. Los últimos deshacen cada corrección de las auditorías. En los primeros intentos dejaron pasar catorce, entre ellos uno que miraba un día del futuro al elegir la lista, y por eso se agregaron pruebas.
- **Ensayo general.** El programa que hará las ocho pruebas se corrió completo con la descarga de Kaiser y precios inventados: las mismas monedas, fechas, volúmenes, listas y horas sin operaciones. Terminó bien todas las veces. No dice nada del resultado real.
- **Cortes al azar.** `correr_ronda2.py` se corrió 600 veces con cuentas de mentira, y cada vez se mató en un momento cualquiera. En 573 no había terminado. Siempre quedó guardado todo o nada, y nunca se vio un resultado sin guardar. También se lanzaron seis copias a la vez, en seis rondas: siempre calculó una sola.

## Los datos descargados

Kaiser corrió la descarga el 26 de diciembre de 2026, y la repitió después de cada auditoría. Los datos salieron siempre idénticos. Claude y ChatGPT los revisaron sin correr la estrategia. La validación solo acepta esos ocho archivos: sus huellas están en `DATOS_REVISADOS`, en `validacion_ronda2.py`. También exige que las velas de la ronda 1 sean las mismas de entonces (`RONDA1_REVISADA`), porque la prueba 6b vuelve a correr sus 17 variantes.

- 711 pares, con 573 monedas distintas. 149 dejaron de operar antes de diciembre de 2025.
- 227 monedas entraron alguna vez en una lista. Todos los meses tienen 36.
- BTC y ETH son idénticas a las de la ronda 1.
- Las 181 monedas que siguen vivas operan en la última hora de noviembre de 2025.
- Ocho monedas dejaron de operar mientras estaban en la lista de 30 o justo después: ERD, LEND, LUNA, RNDR, FTM, BNX (guardada como `BNX.2`), MATIC y EOS. Son las que el rival de la prueba 4 conserva hasta el final.
- Entre los 36 puestos guardados hay una moneda que ya no opera al empezar su mes: ERD, puesto 35 en septiembre de 2020. Operó el día anterior, como piden las reglas. Solo entra en la variante de 36 monedas, que no la puede comprar porque no vuelve a operar.
- Ninguna vela se contradice, en ninguno de los 711 pares. Los archivos de JUV de marzo de 2022 repiten cada vela cuatro veces; se quitaron las 2.232 copias. JUV nunca entró en una lista.
- Faltan 13 meses en medio de CVC y FTT. Son pausas y no errores: esos pares dejaron de operar y después volvieron.
- Hay mínimos muy bajos que sí ocurrieron, como los del 12 de marzo de 2020 y el 10 de octubre de 2025. Pesarán en la parte de la prueba 1 que vende todos los stops al mínimo.

**Antes de otra descarga** hay que hacer dos mejoras en la lectura (B22 y B23 de la quinta auditoría). Una primera fila que dice `open_time` se salta aunque el resto sean números, un carácter nulo corta un número sin avisar, y `separar_monedas` pierde una vela que no está en la hora exacta si se usa sin `revisar_velas`. No se cambió ahora porque obligaría a repetir la descarga, y sus ocho archivos ya están revisados. Se comprobó que no afecta los datos actuales. En las 227 monedas que usa el motor hay 10.819 comienzos de mes, y ninguno perdió su primera vela. La descarga ya mira que cada vela de los 711 pares esté en su hora exacta, y no encontró ninguna fuera. Un carácter nulo solo se vería en los archivos originales, y cada uno coincide con la suma de control que publica Binance.

**Antes de usar otra vez este código** había que corregir cinco puntos menores de la sexta auditoría. Se corrigieron el 30 de diciembre de 2026, para la ronda 3, cada uno con una prueba que falla sin la corrección. Ninguno cambia el resultado del 27 de diciembre: las 14 cuentas, el intervalo de la diferencia y el límite de la prueba 6b se rehicieron con el código corregido y dan lo mismo (`auditorias/herramientas/rehacer_ronda2.py`).

- **B25.** `validar()` toma un turno en el registro antes de calcular. Si dos programas empiezan a la vez, SQLite solo se lo da a uno. Antes lo impedía únicamente `correr_ronda2.py`.
- **B26.** `intervalo_diferencia` da una cifra indefinida si falta el rendimiento de un día. Antes lo saltaba.
- **B27.** En el ensayo de la prueba 3, un Sharpe indefinido detiene el programa. Antes contaba como una derrota.
- **B28.** `sharpe_rapido` mira también un último día incompleto.
- **B29.** Los rendimientos de la ronda 1 se guardan sin el redondeo, igual que los de la ronda 2.

El motor recibe además cuánto arriesga cada señal. Sin ese dato, todo es como estaba.

## El ensayo

El 27 de diciembre de 2026 se corrieron las ocho pruebas completas en 200 mercados inventados, con el código corregido, que es el que usará los datos reales. Se repiten después de cada auditoría. Tras la cuarta y la quinta no cambió ninguna cifra. Son mercados nuevos: no se usaron para escoger ningún límite. Cada uno tiene 74 monedas durante seis años. Se mueven juntas, con una correlación media de entre 0,6 y 0,7, pasan por épocas tranquilas y violentas, nacen y mueren. Nada anterior ayuda a saber si el precio va a subir o a bajar, así que ninguna regla tiene ventaja. Puede ganar por suerte, pero no en promedio.

| Prueba | Mercados que la aprueban, de 200 |
| --- | --- |
| 1. Costos | 60 |
| 2. Datos nuevos | 11 |
| 3. Contra el azar, con 995 | 6 |
| 4. Contra comprar y mantener | 27 |
| 5. Intervalo de confianza | 0 |
| 6. Corrección por intentos | 0 |
| 7. Sensibilidad | 52 |
| 8. Tipo de mercado | 131 |
| **Las ocho** | **0** |

El máximo acordado era 10, así que las pruebas pasan el ensayo. Frente a BTC y ETH, 2 mercados quedaron en *mejora sin demostrar* y 0 en *mejora demostrada*. El detalle de cada mercado está en `resultados/ensayo_ronda2.json`.

Que ninguno de 200 apruebe no quiere decir que sea imposible: la frecuencia real podría llegar a 1,5 de cada 100.

**En mercados que suben.** El 25 de diciembre, con la versión anterior, también se corrieron 60 mercados donde todas las monedas suben 50 % al año, sin que la regla sepa cuándo. Ninguno aprobó las ocho pruebas. Se hizo con un programa aparte, que no quedó en el proyecto.

### La prueba 3

Con el límite de 950, la prueba 3 dejaba pasar demasiadas reglas sin ventaja, porque el azar con el que se compara queda demasiado tranquilo. Durante las señales reales, el cambio de cada hora al cuadrado, frente al ATR de la compra, es en promedio 2,2 veces el del calendario corrido. El programa llama `agitacion` a esa medida. No es exactamente una varianza, porque no se le quita el cambio medio: una subida constante también cuenta. Tiene dos causas:

- Las señales que más duran son las de monedas que subieron mucho, y a un precio más alto la misma posición mueve más dinero cada hora.
- La tendencia suele comprar cuando el precio empieza a moverse más que en los días anteriores, que son los que mide el ATR. Si se mira el cambio en porcentaje, para quitar la primera causa, la medida todavía es unas 1,5 veces la del calendario corrido (se midió aparte, en ocho mercados).

Por eso ahora exige 995. Kaiser aprobó el cambio el 26 de diciembre. Cómo se escogió está al final de `HIPOTESIS_RONDA2.md`. Así queda en mercados nuevos:

| Mercados nuevos | Superan a 950 (regla del 25 de diciembre) | Superan a 995 (regla nueva) |
| --- | --- | --- |
| 800 sin ventaja | 75 de 800 (9,4 %) | **23 de 800 (2,9 %)** |
| Los 200 sin ventaja del ensayo completo | 18 de 200 (9,0 %) | **6 de 200 (3,0 %)** |
| 200 con ventaja, con un Sharpe medio de 0,87 | 188 de 200 (94 %) | **164 de 200 (82 %)** |

Comparar el Sharpe en lugar de la ganancia, con 950, dejaría pasar 14 de 800 (1,8 %) sin ventaja y reconocería 150 de 200 (75 %) con ventaja.

La validación con datos reales mostrará también la agitación, y hay que leerla junto con la prueba 3. En 9 de cada 10 mercados inventados sin ventaja estuvo entre 1,7 y 3,0. En los 50 de 1.000 donde fue de 3 o más, la suerte aprobó 12 veces, el 24 %; en los otros 950, 17 veces, el 2 %. En parte es natural, porque una racha de tendencias largas hace ganar a la estrategia y también sube la agitación. Pero si con datos reales es alta, aprobar la prueba 3 dice menos. Las reglas no se cambian después de ver esa cifra.

## Lo que no se puede comprobar

- Que el archivo de Binance conserve todas las monedas que retiró. Conserva cientos de pares retirados, pero nadie publica la lista completa.
- Que los precios de monedas pequeñas se hubieran podido conseguir con 0,10 % de deslizamiento.
- Que los mercados inventados se parezcan al real en todo. En cada hora, el precio esperado al cierre es el de la apertura. Las monedas que desaparecen se agregaron aparte, y perder una solo puede perjudicar. El mínimo y el máximo de cada vela se sortean por separado, así que no sirven para probar una regla que dependa de cuál se tocó primero.
