# Reglas de la ronda 3: un modelo que califica las señales

**Estado: aprobadas por Kaiser el 29 de diciembre de 2026,** antes de calcular nada con datos reales. Desde ese día el texto no se cambia; si hace falta aclarar algo, se agrega al final, con su fecha. Es la tercera propuesta. ChatGPT la aprobó en su tercera auditoría, y dejó siete precisiones menores que ya están incluidas. Las tres auditorías y sus respuestas están en `auditorias/`: `2026-12-28-chatgpt-reglas-ronda-3.md`, `2026-12-29-chatgpt-reglas-ronda-3-segunda.md` y `2026-12-29-chatgpt-reglas-ronda-3-tercera.md`. Nadie ha calculado una sola nota con datos reales: todo lo que dice este archivo sobre el modelo sale de mercados inventados.

Si algo de este archivo cambia después de ver un resultado, cuenta como una variante nueva. Cuando una regla obliga a suponer algo, se supone en contra del modelo.

## Qué se quiere saber

¿Mejora la cuenta si se arriesga más en las señales que un modelo sencillo califica mejor, y menos en las otras?

La regla de tendencia pierde en 65 de cada 100 operaciones, y unas pocas muy buenas pagan por todas. Si el modelo reconociera cuáles tienen mejor futuro, aunque fuera un poco, convendría arriesgar más en esas y menos en las otras.

**Cambia una sola cosa: cuánto se arriesga en cada señal.** Las monedas, la lista de cada mes, las señales, los stops, los costos y el tope de riesgo de 1 % son los de la ronda 2.

## Cómo funciona

1. Se enciende una señal, y se miran siete datos que ya se conocen a esa hora.
2. El modelo los convierte en una nota de 0 a 100. Una nota de 70 significa que la señal se ve mejor que 70 de cada 100 señales pasadas.
3. La nota decide cuánto se arriesga. Lo normal es lo de la ronda 2: 0,033 % del capital.

| Nota | Riesgo |
| --- | --- |
| 0 | Nada: no se compra |
| 25 | La mitad de lo normal |
| 50 | Lo normal |
| 100 | El doble |

Si las notas promedian 50, se *pide* el mismo riesgo que sin modelo. El que la cuenta *concede* puede ser distinto, porque depende del capital disponible, de las compras simultáneas y del tope de la cartera. Además, nada obliga a que promedien 50. En 9 de cada 10 mercados inventados el riesgo pedido quedó entre 81 % y 113 % de lo normal, y el concedido, entre 78 % y 106 %. Por eso se informan los dos.

## Los siete datos

Todos salen de las velas ya descargadas y revisadas. Se escogieron por la razón que tienen detrás, sin mirar cómo se relacionan con las ganancias reales.

| N.º | Dato | Qué mide | Por qué podría servir |
| --- | --- | --- | --- |
| 1 | Impulso corto | Cuánto subió la moneda en 30 días, medido en días normales de esa moneda | Lo que viene subiendo con fuerza suele seguir unas semanas |
| 2 | Impulso largo | Lo mismo en 90 días | Distingue una tendencia larga de un rebote |
| 3 | Impulso de BTC | El dato 1, calculado con BTC | Las demás monedas dependen mucho de BTC |
| 4 | Amplitud | Qué parte de las 30 monedas tiene la señal encendida | Una subida general es distinta de la de una sola moneda |
| 5 | Volatilidad | Cuánto se mueve la moneda ahora, frente a lo normal en 90 días | Una ruptura después de la calma puede ser distinta de una en plena agitación |
| 6 | Volumen | Cuánto dinero movió en las últimas 24 horas, frente a lo normal en 30 días | Una ruptura con mucho dinero detrás puede ser más firme |
| 7 | Racha | Cómo les fue a las últimas 20 operaciones cerradas, de cualquier moneda | Las tendencias podrían venir por épocas |

**Al modelo no se le dice qué moneda es, ni su puesto por volumen.** En la ronda 2 ya vimos que BTC y ETH rindieron más. Decírselo sería usar dos veces el mismo resultado. Algún dato puede dar una pista: en una señal de BTC, el 1 y el 3 son iguales.

## El modelo

Es una suma de puntos. Cada dato suma o resta según su valor, y el modelo aprende de las señales pasadas cuántos puntos da cada uno. Se llama regresión lineal con freno.

El freno evita que se entusiasme con pocos ejemplos: se parece a agregarle 300 señales en las que ningún dato importó.

**Cuándo aprende.** El día 1 de cada mes a las 00:00 UTC vuelve a aprender desde cero, con todas las operaciones de la lista desde enero de 2020 que ya se cerraron. Con eso califica todas las señales del mes. Una operación abierta no cuenta, porque todavía no se sabe cómo termina. Es lo que el plan V3.0 llama *purging*.

**Con qué monedas aprende.** Con las 30 de la ronda 2. Esa versión se descartó como forma de repartir el dinero, pero sirve para dar ejemplos: son 1.041 operaciones, y con BTC y ETH solo hay 74.

**En qué período se examina.** De enero de 2022 a noviembre de 2025: 47 meses y unas 680 operaciones. Los años 2020 y 2021 solo sirven para aprender. En enero de 2022 el modelo empieza con unas 350 operaciones cerradas.

**Desde cuándo hay historia.** Las velas empiezan en octubre de 2019. Los siete datos usan esos meses, aunque las señales que cuentan sean las de enero de 2020 en adelante.

## Cómo se decide

Son dos preguntas distintas, y se responden en orden.

### Primera: ¿el modelo ayuda?

Se comparan dos cuentas de 20.000 USDT simulados que empiezan el 1 de enero de 2022, con las mismas señales y los mismos costos. En una, cada señal arriesga según su nota. En la otra, todas arriesgan lo normal.

| Resultado | Condiciones | Qué pasa |
| --- | --- | --- |
| **Mejora demostrada** | El Sharpe con notas es mayor, y además se cumplen las cuatro condiciones de abajo | Repartir el riesgo con estas notas mejoró la cuenta, según estas condiciones. Se pasa a la segunda pregunta |
| **Mejora sin demostrar** | El Sharpe con notas es mayor, pero falta alguna condición | No se acepta. Pasa a la ronda 4 como candidato, con datos nuevos |
| **No mejora** | Cualquier otro caso | Se descarta esta combinación: los siete datos juntos, este modelo y esta forma de repartir el riesgo. La ronda 4 prueba con otros datos, de la misma forma |

Las cuatro condiciones:

1. **La diferencia sigue por encima de cero al sortear los meses.** Es el intervalo del 95 % de la diferencia de Sharpe, con bloques de seis meses. El cálculo es el de la ronda 2.
2. **Las notas valen más en su lugar.** El Sharpe con cada nota en su señal supera al de al menos 97,5 de cada 100 giros (ver abajo).
3. **Aguanta costos más altos.** Con costos por 1,5, la cuenta con notas también tiene mejor Sharpe que la otra.
4. **No depende de un número exacto.** La mejora sigue siendo positiva en las diez variantes de la tabla de más abajo.

**Qué no prueba una mejora demostrada**

- **Que el modelo reconozca las buenas operaciones.** La mejora también puede venir de arriesgar menos en total, de acertar solo el momento, o de la suerte. En un mercado inventado sin tendencias salió demostrada, aunque el tercio de señales con mejores notas perdió lo mismo que el peor: −0,34 veces lo arriesgado. Por eso se informan los aciertos y el riesgo de cada cuenta.
- **Que la mejora se reparta entre muchos meses.** Una que sale de tres días, en tres meses distintos, puede cumplir la condición 1. Por eso se informa cuánta queda sin los tres meses que más ayudaron.

*No mejora* tampoco quiere decir que cada dato por separado no sirva. Volver a usar uno pide escribir antes otra hipótesis.

### Segunda: ¿entra al sistema?

Ayudar no basta: un modelo puede hacer que se pierda menos y seguir perdiendo. Para entrar, la cuenta de 30 monedas con notas tiene que cumplir todo esto, en los mismos 47 meses:

1. La mejora está demostrada.
2. Gana dinero, con los costos normales y con costos por 1,5, y la parada no salta en ninguna de las dos.
3. Su Sharpe es mayor que el de la cuenta de BTC y ETH de la ronda 2: sin notas, con 0,5 % de riesgo por operación, y también desde el 1 de enero de 2022.
4. Aprueba las ocho pruebas, como dice el anexo.

Si falla en algo, o si una de las pruebas no se puede completar, no opera. El examen final sigue cerrado hasta tener el sistema completo.

Superar por poco a la cuenta de BTC y ETH cumple el punto 3, pero no demuestra que el modelo sea mejor que ella. La cuenta de BTC y ETH con notas se informa aparte, y no reemplaza esta comparación.

### La prueba de los giros

¿Y si el modelo solo tuvo suerte? Se ponen las señales en orden y se corren las notas, como si formaran un círculo: cada señal recibe la nota que le tocaba a otra, siempre a la misma distancia. Las notas son las mismas y en el mismo orden, pero ya no corresponden a su señal.

Se prueban todas las distancias posibles, menos el 5 % de cada extremo: unos 600 giros. Si las notas sirven, en su lugar correcto deben ganarle a casi todos.

Superar 97,5 de cada 100 giros no quiere decir que la suerte pase 2,5 de cada 100 veces. Las monedas se mueven juntas y muchas señales se encienden a la misma hora, y los giros solo conservan parte de eso. Por eso la suerte se mide aparte, en mercados inventados.

### Qué tan bien decide

La primera pregunta se corrió completa en 2.600 mercados inventados que no se usaron para escoger las reglas. De la segunda solo se midió si la cuenta gana dinero y si salta la parada. No se corrieron ahí la comparación con BTC y ETH ni las ocho pruebas. Por eso la tabla dice cada cuánto sale *mejora demostrada*, y no cada cuánto entraría al sistema un modelo inútil.

Se repite con `python exploracion_ronda3.py`, y el detalle de cada mercado está en `resultados/exploracion_ronda3.json`.

| En esos mercados | Mejora demostrada | Mejora sin demostrar | No mejora |
| --- | --- | --- | --- |
| **Los datos no dicen para dónde va el precio** (600 de cada uno) | | | |
| No hay tendencias | 33 (5,5 %) | 300 | 267 |
| Hay tendencias, pero los datos son de otro mercado | 23 (3,8 %) | 237 | 340 |
| **Un dato sirve** (200 de cada uno) | | | |
| Distingue algo las señales buenas | 42 (21,0 %) | 116 | 42 |
| Las distingue mucho | 90 (45,0 %) | 88 | 22 |
| **Casos aparte** (200 de cada uno) | | | |
| La fuerza de las tendencias va por épocas de unos meses | 9 (4,5 %) | 95 | 96 |
| Un dato las distingue mucho, y desde 2023 engaña al revés | 12 (6,0 %) | 82 | 106 |

«Algo» quiere decir que, si las señales se ordenan por ese dato, el tercio mejor gana en promedio 1,4 veces lo que arriesga, y el peor, 0,2. «Mucho», 2,0 y 0,2. El modelo no sabe cuál es el dato bueno: tiene que descubrirlo.

- **Si los datos no dicen para dónde va el precio, la suerte pasa 4 o 6 de cada 100 veces.** Con el margen de error, la cifra real está entre 4 y 8 sin tendencias, y entre 2 y 6 con datos de otro mercado. No se puede asegurar que sea menos de 5.
- **El segundo caso es el que mejor mide la suerte.** Ahí los datos salen de otro mercado, que no tiene nada que ver con la ganancia de la señal, y no dejan ver de qué moneda era. En el primero podrían servir para otra cosa: a unas señales los costos les pesan más que a otras.
- **Pasar por suerte no alcanza para entrar al sistema.** De esas 33 mejoras sin tendencias, 19 no cumplían el requisito de ganar dinero con los dos niveles de costos: 14 perdían con los normales y 5 solo con costos por 1,5. Se quedarían en la segunda pregunta.
- **Si un dato sirve, lo más común es no poder demostrarlo.** Se demuestra 21 de cada 100 veces si distingue algo, y 45 si distingue mucho.
- **«Mejora sin demostrar» no es una buena noticia por sí sola.** Sale entre 40 y 50 de cada 100 veces aunque los datos no digan nada.
- **Unos pocos meses pesan mucho.** Sin los tres que más ayudaron, el promedio de las mejoras demostradas baja al 67 % de lo que era cuando un dato distingue mucho, y al 60 % cuando es suerte.
- **Si las tendencias van por épocas,** un dato como la racha podría saber algo. En la práctica el modelo no lo aprovecha: en promedio la cuenta no mejora.
- **Si la relación se invierte,** las reglas lo aprueban 6 de cada 100 veces, como si fuera suerte.
- **Comprobación aparte.** El control de la segunda propuesta usaba los datos de la moneda con el mismo puesto en el otro mercado. Eso deja una pista, porque BTC y ETH casi siempre van de primeros en las dos listas. Con él pasan 20 de 600 (3,3 %).

**Por qué dos condiciones contra la suerte.** Cada una por separado deja pasar más. Sin tendencias, el intervalo solo aprueba 67 de 600, los giros solos, 38, y los dos juntos, 33. Con datos de otro mercado, 38, 35 y 23. Las condiciones 3 y 4 cambiaron una sola decisión en los 2.600 mercados: están por si el mercado real se comporta distinto.

## Variantes

Cada número escogido se cambia 20 % abajo y arriba, de a uno. Sirven para comprobar la condición 4. **Ninguna puede reemplazar después a la principal.**

| Número | Principal | Variantes |
| --- | --- | --- |
| Días del impulso corto, del de BTC y del volumen | 30 | 24 y 36 |
| Días del impulso largo y de la volatilidad | 90 | 72 y 108 |
| Operaciones de la racha | 20 | 16 y 24 |
| Freno | 300 | 240 y 360 |
| Tope de ganancia al aprender | 5 veces el riesgo | 4 y 6 |

**Intentos.** El registro tiene 27 variantes. Esta ronda suma 12: la principal, las diez de la tabla y las mismas notas en la cuenta de BTC y ETH. Quedan 39. Si se llega a las ocho pruebas, la 7 suma otras ocho, y quedan 47. Todas quedan en el registro, con sus rendimientos de cada día.

## Qué se informa sin decidir nada

- **Aciertos:** cuánto ganó en promedio el tercio de señales con mejores notas, el intermedio y el peor. Y si la nota y la ganancia van más juntas que en los giros.
- **Concentración:** cuánta mejora queda sin los tres meses que más ayudaron, y cuánto puso cada mes.
- **Por qué no entra, si no entra:** la ganancia con cada nivel de costos y si saltó cada parada, por separado.
- **Moneda o momento:** qué pasa si las notas de las señales que se encienden a la misma hora se reparten al azar entre ellas. Dice si el modelo distingue una moneda de otra, o solo un momento de otro.
- **Riesgo de cada cuenta:** el pedido y el concedido, el que estuvo abierto en promedio, el dinero invertido, las horas sin nada abierto, las compras que redujo el tope, y las señales que se perdieron por nota cero o por falta de espacio.
- **Aprendizaje de cada mes:** cuántas operaciones se habían cerrado y con cuántas de ellas aprendió, cuántas seguían abiertas y desde cuándo, cuántos puntos dio cada dato, y a cuántas señales les faltó alguno.
- **Memoria contra aprendizaje:** los mismos aciertos en las señales con que aprendió y en las nuevas.
- **Las mismas notas en la cuenta de BTC y ETH.** Es la que más interesa mejorar, pero tiene 52 operaciones en estos meses. Con tan pocas no se puede demostrar nada.

## Qué queda fuera, a propósito

- **Las señales que ya venían encendidas** cuando la moneda entró a la lista. Es la objeción más fuerte de ChatGPT a la ronda 2, y puede valer una ronda propia. Meterla ahora sería cambiar dos cosas a la vez.
- **Decidir con los aciertos.** ChatGPT propuso medir directamente si las mejores notas ganan más, sin pasar por la cuenta. Se compararon 20 formas de decidir con la propuesta, 17 de ellas con los aciertos, en unos 75 mercados inventados de cada clase. Con la misma cantidad de falsos aprobados, ninguna detectó más. En los mercados de la tabla se repite. Si los aciertos reemplazan a los giros, la suerte pasa casi igual (30 contra 33 de 600 sin tendencias, y 18 contra 23 de 600 con datos de otro mercado). Pero un dato que sirve se demuestra menos: 28 contra 42 de 200 si distingue algo, y 64 contra 90 si distingue mucho. Por eso los aciertos solo se informan.
- **Aprender solo de los últimos 24 meses.** Si la relación entre los datos y la ganancia es estable, se pierde parte de la mejora (0,10 de Sharpe contra 0,15 cuando un dato distingue mucho). Si a mitad de camino se invierte, se gana (+0,06 contra −0,08). No hay forma de saber cuál será el caso, y se escogió toda la historia.
- **Un modelo de árboles.** Mejoró menos que este (0,13 contra 0,19 de Sharpe): con pocos ejemplos, lo sencillo aprende mejor.
- **Aprender con más monedas que las 30.** Casi duplicar los ejemplos no mejoró nada (0,19 en los dos casos). Como las monedas se mueven juntas, una más repite en buena parte lo que ya se sabía.
- **Bajar datos de 2017 a 2019.** Permitiría examinar los 71 meses. La mejora de un dato que distingue mucho se demostraría 42 de cada 100 veces, y no 37. Es poco para otra descarga y otra ronda de auditorías.
- **Flujo de órdenes, futuros y noticias.** Entran en las rondas 4 y 5, con este mismo procedimiento.

Las tres comparaciones de árboles, monedas y años se hicieron con la primera versión del programa de ensayo, que no usaba los meses de 2019. No se repitieron. Sirvieron para escoger un diseño, pero no son conclusiones comprobadas: el error pudo afectar más a un lado que al otro.

## Qué se espera

Lo más probable es que no se demuestre una mejora. Los datos que salen del precio son los más conocidos, y con unas 680 operaciones hay poco para probarlo. Aun así la ronda sirve: deja listo y auditado el procedimiento con el que después se miden los datos nuevos.

## Puntos débiles

- **Es difícil que se note una mejora real.** Está en la tabla de «Qué tan bien decide».
- **El período ya se vio.** Quien escogió los siete datos conoce los resultados de las rondas 1 y 2. No se miró su relación con las ganancias, pero la evidencia independiente sigue siendo el examen final.
- **Las monedas se mueven juntas.** 680 operaciones no son 680 casos independientes. Ni el intervalo ni los giros lo resuelven del todo.
- **El intervalo no vuelve a entrenar el modelo.** Toma las notas como están y sortea los meses. Dice qué tan segura es la diferencia entre estas dos cuentas, no qué haría el modelo si aprendiera de otra historia.
- **La relación puede cambiar con los años.** Entonces el modelo aprendería algo viejo. Si se invierte a mitad de camino, las reglas casi nunca lo aprueban, pero el modelo tampoco se corrige a tiempo: en esos mercados la cuenta empeora un poco.
- **Se aprende primero de las pérdidas.** Las operaciones malas se cierran antes que las buenas, así que los ejemplos más recientes son algo pesimistas.
- **La cuenta de 30 monedas parte de atrás.** De 2022 a 2025 su Sharpe fue de 0,53, y el de BTC y ETH, de 0,95. Aunque las notas ayuden, alcanzar a BTC y ETH es difícil.

## Decisiones que no tienen una única respuesta

1. Los siete datos.
2. Que la nota lleve el riesgo de cero al doble.
3. Exigir a la vez el intervalo y 97,5 de cada 100 giros.
4. Volver a aprender cada mes, desde cero y con toda la historia.
5. El freno de 300 y el tope de 5.
6. Usar 2020 y 2021 solo para aprender.
7. En las ocho pruebas, que la nota viaje con su señal.

## Las cuentas, con detalle

Para quien las programe, las revise o las repita. `C` es el precio de cierre, `t` es la vela en que se enciende la señal, ya cerrada, y los días se cuentan hacia atrás desde `t`, de 24 en 24 horas.

| Dato | Fórmula |
| --- | --- |
| `s` | Desviación muestral (se divide entre 29) de los 30 últimos cambios diarios, `ln(C(t − j días) / C(t − (j + 1) días))`, con `j` de 0 a 29 |
| Impulso corto | `ln(C(t) / C(t − 30 días)) / (s × √30)` |
| Impulso largo | `ln(C(t) / C(t − 90 días)) / (s × √90)`, con la misma `s` de 30 días |
| Impulso de BTC | El impulso corto de BTC en `t`. En una señal de BTC repite el dato 1, y se dejan los dos |
| Amplitud | Monedas de la lista del mes con la señal encendida al cierre de `t`, entre las monedas de la lista |
| Volatilidad | `ln(v(t) / M)`, donde `v` es el ATR diario entre el precio y `M` es la mediana de los 90 últimos valores de `v`, uno por día, contando el de `t` |
| Volumen | `ln((Q(t) + 1) / (M + 1))`, donde `Q` son los USDT movidos en 24 horas y `M` es la mediana de los 30 tramos anteriores, sin el de `t` |
| Racha | Promedio del resultado de las últimas 20 operaciones que cerraron antes de `t`. Si hay entre 5 y 19, el de las que haya. Con menos de 5, el dato falta |

**Sobre los datos**

- **La amplitud cuenta señales, no posiciones.** Cuenta también la moneda que ya salió por su stop y la que venía encendida desde antes de entrar en la lista. Si varias se encienden a la misma hora, todas cuentan para todas.
- **El ATR** es el de la ronda 2: los 14 días completos anteriores. Un día en que la moneda todavía no tenía ATR no entra en la mediana.
- **Qué operaciones enseñan y forman la racha:** todas las señales de la lista desde enero de 2020, cada una como si se operara sola y con los costos normales, aunque el modelo le haya puesto cero o a la cuenta no le quedara espacio. Si aprendiera solo de lo que compró, nunca sabría si se equivocó al descartar una.
- **Resultado de una operación:** su ganancia con costos, entre lo que planeaba arriesgar. Para aprender y para la racha se limita a entre −2 y +5.
- **Orden de la racha:** por hora de cierre. Una que cierra en la misma hora de la señal no cuenta. Si dos cierran a la vez, va primero la que se encendió primero, y si también coinciden, la de mejor puesto.
- **Una moneda con menos de 90 días** usa los que tenga, en el cambio de precio, en la raíz y en las medianas. La lista exige al menos 60.
- **En las variantes,** 24 y 36 días cambian también la `s` del impulso largo. Un tope de 4 o de 6 cambia lo que se aprende y también la racha. Las rachas de 16 y de 24 también usan las que haya desde la quinta.

**Sobre el modelo**

- `Z` son los siete datos de cada señal con que se aprende. A cada uno se le resta su media y se divide entre su desviación poblacional (la que divide entre `n`), las dos de esas mismas señales, y se limita a entre −3 y +3. Un dato que tuvo el mismo valor en todas ellas no se puede dividir: vale cero ese mes, al aprender y al calificar.
- `y` es el resultado de esas señales, ya limitado.
- `puntos = (ZᵀZ + 300 I)⁻¹ Zᵀ (y − media de y)`. `I` es la matriz identidad de 7 × 7.
- El pronóstico de una señal es la suma de sus siete datos, ajustados igual, por los puntos.
- **Nota:** 100 por la parte de las señales con que se aprendió que tienen un pronóstico menor, más la mitad de las que lo tienen igual. Si el modelo no distingue nada, todas sacan 50.
- **Riesgo:** 1 % entre 30, por la nota entre 50. El tope total de 1 %, las compras simultáneas y la parada son los de la ronda 2.

**Cuando algo falta o no tiene sentido**

- **Falta un dato.** Solo se espera con la racha, en las primeras semanas de 2020: necesita cinco operaciones cerradas. Esa señal recibe un 50 y no se usa para aprender. Se informa cuántas fueron.
- **El programa se detiene, sin dar ningún veredicto,** en estos casos:
  - Un dato da infinito, una señal queda sin nota, una operación cerrada no tiene resultado o un mes tiene menos de 200 ejemplos.
  - A una cuenta le falta, le sobra o se le repite una hora, o las horas no vienen en orden. Tienen que ser exactamente las del período: 34.320 en los 47 meses.
  - Una cifra necesaria para decidir no es un número finito: los dos Sharpe, los dos extremos del intervalo, los giros, los costos altos o cualquiera de las diez variantes. También si el problema aparece en uno solo de los sorteos.
- **Una cuenta que se movió sin variar no tiene Sharpe,** y eso también detiene el programa. Una que no se movió sí tiene: vale 0, por la regla del 27 de diciembre.
- **Si se detiene la corrida con los datos reales,** nadie ve ninguna cifra, solo la causa. El caso se resuelve con una regla escrita, que pasa otra vez por ChatGPT y por Kaiser, y después se corre de nuevo.
- **Sharpe:** el de la ronda 2, con sus mismas protecciones. Es la misma función en la decisión, los giros, las variantes, los costos y las ocho pruebas.

**Sobre las comparaciones**

- **Giros:** las señales de la lista que se encienden desde enero de 2022 van en orden de llegada, y las notas se corren `k` lugares. `k` va del 5 % al 95 % del número de señales.
- **Intervalo:** el de la ronda 2, con estos 47 meses. Son 10.000 sorteos (semilla 0) de bloques de seis meses seguidos, los mismos para las dos cuentas. Si en alguno hay una cuenta quieta, vale la regla del 27 de diciembre.
- **Costos por 1,5:** se cambian en las dos cuentas. Las notas son las mismas.
- **Aciertos:** se usa el resultado limitado de cada señal, como si se operara sola. Las que siguen abiertas al final no cuentan. En los tercios, las que sacaron la misma nota cuentan todas con la ganancia media de su grupo, para que el orden de llegada no invente una diferencia. En los giros, cada señal conserva su propia ganancia. Con menos de tres señales cerradas se informa que no se pudo medir.
- **Riesgo pedido y concedido:** el pedido es el promedio de las notas, dividido entre 50. El concedido es la suma de lo que planeaba perder cada compra, como parte del capital que había, dividida entre la misma suma en la cuenta sin notas.
- **Concentración:** se quitan los tres meses en que la cuenta con notas le sacó más ventaja a la otra, sumando los rendimientos de cada día, y se calcula otra vez la diferencia de Sharpe.
- **Notas repartidas en la misma hora:** 200 repartos, con la semilla 0. Una señal que se encendió sola conserva su nota.
- **Las notas en BTC y ETH:** ahí lo normal es 0,25 % por operación, para que una nota de 100 no pase del 0,5 % que se arriesgó en la ronda 2.

**Sobre los mercados del ensayo**

Son los de `ensayo_ronda2.mercado_inventado`. Cuando un dato distingue, la fuerza de las tendencias depende de un dato `z`: `0,027 × máx(0, 1 + z)` si distingue mucho, y `0,032 × máx(0, 1 + z / 2)` si distingue algo. `z` cambia despacio, con una memoria de 60 días, mitad común y mitad propio de cada moneda. El modelo lo ve en el lugar del volumen, y no sabe que es el bueno.

- **Datos de otro mercado:** el mercado es el del dato que distingue mucho. Pero cada señal recibe los siete datos de otro, inventado aparte de la misma forma, medidos a la misma hora. Cambian como cambian los de verdad.
  - **Qué moneda los presta** se decide por sorteo. Cada mes, a cada puesto de la lista le toca al azar un puesto de la otra lista, sin repetir. Todas las señales de ese puesto en el mes usan esa moneda, también en las variantes.
  - Si esa moneda ya no opera a la hora de la señal, presta la siguiente del sorteo que siga viva. Después de la última sigue la primera.
  - Antes de repartir se revisan todas las listas de la otra, desde enero de 2020. Cada una debe tener 30 monedas distintas. Si no, o si a la hora de una señal no queda ninguna viva, el programa se detiene.
  - El sorteo queda fijo antes de calcular nada: `default_rng([semilla, 557]).permuted(…, axis=1)`, sobre una fila de 30 puestos por cada mes desde octubre de 2019. La semilla del mercado que presta es la misma más 1.000.000.
  - El dato 6 que presta no es su volumen: es su `z`.
  - **Qué se conserva de la señal original:** la hora, y que dos señales de la misma moneda en un mismo mes reciben los datos de la misma moneda prestada. Lo que desaparece es la relación entre el puesto de la original y la moneda que presta. El modelo no tiene cómo aprovecharlo: durante el mes no vuelve a aprender, y al mes siguiente el reparto es otro.
- **La moneda del mismo puesto:** igual, pero sin sorteo. Presta la que tiene en la otra lista el mismo puesto de la original y, si ya no opera, la siguiente de la lista.
- **Por épocas:** la fuerza es `0,035 × máx(0, 1 + 0,9 × w)`. `w` es igual para todas las monedas y tiene una memoria de 120 días.
- **Se invierte:** desde enero de 2023 la fuerza es `0,027 × máx(0, 1 − z)`.
- **Los tercios de «algo» y «mucho»:** se ordenan las señales del examen por la `z` de su moneda en ese día, y se promedia lo que ganó cada una entre lo que arriesgaba, sin limitar. Las cifras son el promedio de los 200 mercados. En el archivo de resultados son `dato_bajo`, `dato_medio` y `dato_alto`, y no se deben confundir con `tercio_bajo`, `tercio_medio` y `tercio_alto`, que ordenan por la nota y usan la ganancia limitada.
- **Semillas:** la tabla usa las 80.000 a 80.599, las mismas de la segunda propuesta. Los escenarios comparten semillas, y sus mercados se parecen en parte: por eso cada uno se lee aparte y no se suman. Las que sirvieron para diseñar y comparar son menores: la última es la 71.079. Las 90.000 a 90.399 quedan reservadas para el ensayo del programa definitivo, y nadie las corre antes.

## Anexo: las ocho pruebas en esta ronda

Solo se usan si la mejora se demuestra, la cuenta gana dinero y su Sharpe supera al de BTC y ETH. Los límites son los de la ronda 2 (`HIPOTESIS_RONDA2.md`). Se escriben ahora para no tener que decidir nada después de ver un resultado. El programa puede esperar hasta que haga falta.

Todas las cuentas empiezan el 1 de enero de 2022 con 20.000 USDT y terminan el 30 de noviembre de 2025. **La nota es parte de la señal:** se calcula una vez, con los costos normales, y la acompaña a donde vaya. Solo la prueba 7 vuelve a entrenar el modelo.

| N.º | Prueba | Cómo se aplica aquí |
| --- | --- | --- |
| 1 | Costos | Las notas no cambian: ni con costos por 1,5, ni con los stops al mínimo, ni en las 1.000 mezclas. El sorteo de las mezclas se explica abajo |
| 2 | Datos nuevos | 2022 y 2023 contra 2024 y 2025, con cuenta nueva en cada tramo. Cada mes usa el modelo que le toca, que aprendió de todo lo anterior |
| 3 | Contra el azar | El círculo son estos 47 meses. Cada señal lleva a la nueva fecha su duración, su puesto y su nota. Hay que superar a 995 de los 1.000 calendarios, que es el límite del 26 de diciembre |
| 4 | Contra comprar y mantener | Los dos rivales empiezan también el 1 de enero de 2022 |
| 5 | Intervalo de confianza | 47 meses en lugar de 71, con los mismos bloques de seis |
| 6 | Corrección por intentos | 47 variantes. En la parte b), las 27 anteriores se corren otra vez con cuenta nueva desde el 1 de enero de 2022, y sus señales conocen la historia anterior. No suman intentos: son las mismas en otro período |
| 7 | Sensibilidad | Las ocho variantes de la ronda 2: 384 y 576 velas, 192 y 288 velas, stop de 1,6 y de 2,4, y 24 y 36 monedas. Cada una se rehace completa, como se explica abajo |
| 8 | Tipo de mercado | Igual, con estos 47 meses |

**En la 1, el sorteo es de todas las señales.** En cada mezcla se saca un número al azar por cada señal encendida desde el 1 de enero de 2022, en orden de llegada y antes de quitar las que tienen nota cero: `default_rng(semilla).random(n) < 0,5`. Si dos se encienden a la vez, va primero la de mejor puesto. La señal conserva su número aunque no se compre. Así, con la misma semilla, una nota no cambia la suerte de las demás señales.

**En la 7, cada variante empieza de cero.** Con sus propios números, y desde enero de 2020, se vuelven a sacar las señales, las listas, cada operación como si fuera sola, su cierre y su resultado, la racha, la amplitud, el aprendizaje de cada mes y las notas. Nada viene de la versión principal. El modelo no cambia: los mismos siete datos, con el freno de 300 y el tope de 5. Con 24 y 36 monedas, lo normal es 1 % entre 24 y entre 36: en una cuenta de 20.000 USDT, una nota de 50 arriesga 8,33 y 5,56 USDT.

**En la 3, la nota no se calcula de nuevo.** Al correr el calendario las señales cambian de orden, y cada una conserva la suya. Una señal movida ya no es una ruptura de verdad, y sus siete datos no dirían nada. Algunas llegan a una fecha anterior con una nota que se calculó después. No es usar el futuro para ganar: esa cuenta no pretende ser posible, y nunca se presenta como una estrategia. Solo sirve para comparar.

**En todas, las cifras tienen que existir.** Lo que detiene el programa en la primera pregunta también lo detiene aquí, en cada tramo, variante y remuestreo. Cada período debe tener sus días exactos: 730 y 700 en los dos tramos de la 2, y 1.430 en los demás. Un remuestreo tiene siempre 47 meses completos. Como no todos duran lo mismo, sus días varían, de 1.417 a 1.441.

**Son dos etapas.** La primera responde si el modelo ayuda, si gana dinero y si supera a BTC y ETH. Su resultado se guarda en `registro.db` antes de mostrarse, y no se cambia ni se repite. Las ocho pruebas van en la segunda, si hacen falta. Parten de las notas y las cuentas ya guardadas, y su programa también lo audita ChatGPT antes de correr.

**Si una prueba no se puede completar, el modelo no entra al sistema.** Ninguna prueba ni variante se omite, se cambia por otra ni se calcula con otro criterio.

- Si la detiene una de estas reglas, cuenta como no aprobada. Por ejemplo, una variante de la 7 que solo tenga 199 ejemplos en enero de 2022.
- Si la detiene una falla del programa, la entrada queda pendiente. Se corrige la falla sin tocar ninguna regla, ChatGPT la revisa, y se corre esa prueba con las mismas notas, semillas y límites.
- Si no está claro cuál de las dos fue, cuenta como regla.

**Aprobar las ocho es muy difícil.** Con 47 intentos y 47 meses, la 6a exige un Sharpe anual cercano a 2. Es una orientación: con las formas más comunes de los rendimientos sale entre 1,9 y 2,1, y con formas extremas puede quedar por fuera. Lo que decide es que la cifra corregida llegue a 0,95. El mejor que se ha visto en el proyecto es 1,38, el de BTC y ETH en la ronda 2. Si un modelo ayuda y se queda aquí, la respuesta no es bajar el límite, sino juntar evidencia nueva.

## Orden de trabajo

1. ChatGPT critica estas reglas. *Hecho: aprobó la tercera propuesta.*
2. Claude corrige o responde. *Hecho.*
3. Kaiser las aprueba y las sube a GitHub. Esa fecha demuestra que son anteriores a los resultados. *Hecho: el 29 de diciembre de 2026.*
4. Claude programa los datos, el modelo y el riesgo por señal, con sus pruebas, y corrige las observaciones B25 a B29. El riesgo de cada señal entra al motor como un dato más, sin cambiarle el código al vuelo como hace el programa de ensayo. Las ventas al mínimo de la prueba 1, que el de ensayo no sabe hacer, también quedan cubiertas. Antes de seguir, el programa pasa dos controles con mercados inventados:
   - Da lo mismo que `exploracion_ronda3.py`, mercado por mercado, en los primeros 40 de cada escenario.
   - En 800 nuevos, 400 sin tendencias y 400 con datos de otro mercado y la moneda por sorteo, salen como máximo 29 *mejoras demostradas* en cada grupo de 400. Es una alarma, no una garantía: si la suerte pasara 5 de cada 100 veces, la pasaría 98 de cada 100; si pasara 10, solo 4. Si salta, se busca la causa. Cambiar un límite obliga a volver al paso 1.
5. ChatGPT audita, antes de que nadie vea un resultado.
6. Claude corre la primera etapa una sola vez, con el procedimiento de la ronda 2: primero se guarda y después se muestra. Si hacen falta las ocho pruebas, siguen el mismo camino: programa, auditoría y una sola corrida.
7. ChatGPT intenta tumbarlo.
