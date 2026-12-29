# Reglas de la ronda 3: un modelo que califica las señales

**Estado:** segunda propuesta, del 28 de diciembre de 2026, sin aprobar. Corrige los trece puntos que encontró ChatGPT en la primera (`auditorias/2026-12-28-chatgpt-reglas-ronda-3.md`). Nadie ha calculado una sola nota con datos reales: todo lo que dice este archivo sobre el modelo sale de mercados inventados.

Si algo de este archivo cambia después de ver un resultado, cuenta como una variante nueva. Cuando una regla obliga a suponer algo, se supone en contra del modelo.

## Qué se quiere saber

¿Un modelo sencillo puede distinguir, antes de comprar, las señales buenas de las malas?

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

Si las notas promedian 50, se arriesga en total lo mismo que sin modelo, y una mejora viene de repartir mejor. Pero nada obliga a que promedien 50. En mercados inventados, el riesgo pedido quedó entre 82 % y 113 % de lo normal en 9 de cada 10 casos. Por eso se informa cuánto arriesgó cada cuenta.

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
| **Mejora demostrada** | El Sharpe con notas es mayor, y además se cumplen las cuatro condiciones de abajo | Las notas quedan como una pieza comprobada, y se pasa a la segunda pregunta |
| **Mejora sin demostrar** | El Sharpe con notas es mayor, pero falta alguna condición | No se acepta. Pasa a la ronda 4 como candidato, con datos nuevos |
| **No mejora** | Cualquier otro caso | Se descarta esta combinación: los siete datos juntos, este modelo y esta forma de repartir el riesgo. La ronda 4 prueba con otros datos, de la misma forma |

Las cuatro condiciones:

1. **No depende de unos pocos meses.** El intervalo del 95 % de la diferencia de Sharpe queda por encima de cero. Es el mismo cálculo de la ronda 2.
2. **Las notas saben algo.** El Sharpe con las notas en su lugar supera al de al menos 97,5 de cada 100 giros (ver abajo).
3. **Aguanta costos más altos.** Con costos por 1,5, la cuenta con notas también tiene mejor Sharpe que la otra.
4. **No depende de un número exacto.** La mejora sigue siendo positiva en las diez variantes de la tabla de más abajo.

*No mejora* no quiere decir que cada dato por separado no sirva. Volver a usar uno pide escribir antes otra hipótesis.

### Segunda: ¿entra al sistema?

Ayudar no basta: un modelo puede hacer que se pierda menos y seguir perdiendo. Para entrar, la cuenta de 30 monedas con notas tiene que cumplir todo esto, en los mismos 47 meses:

1. La mejora está demostrada.
2. Gana dinero, con los costos normales y con costos por 1,5, y la parada no salta en ninguna de las dos.
3. Su Sharpe es mayor que el de la cuenta de BTC y ETH, que también empieza el 1 de enero de 2022.
4. Aprueba las ocho pruebas, como dice el anexo.

Si falla en algo, no opera. El examen final sigue cerrado hasta tener el sistema completo.

### La prueba de los giros

¿Y si el modelo solo tuvo suerte? Se ponen las señales en orden y se corren las notas, como si formaran un círculo: cada señal recibe la nota que le tocaba a otra, siempre a la misma distancia. Las notas son las mismas y en el mismo orden, pero ya no corresponden a su señal.

Se prueban todas las distancias posibles, menos el 5 % de cada extremo: unos 600 giros. Si las notas sirven, en su lugar correcto deben ganarle a casi todos.

Superar 97,5 de cada 100 giros no quiere decir que la suerte pase 2,5 de cada 100 veces. Las monedas se mueven juntas y muchas señales se encienden a la misma hora, y los giros solo conservan parte de eso. Por eso la suerte se mide aparte, en mercados inventados.

### Qué tan bien decide

Estas reglas se corrieron completas en mercados inventados que no se usaron para escogerlas. Se repite con `python exploracion_ronda3.py`, y el detalle de cada mercado está en `resultados/exploracion_ronda3.json`.

| En esos mercados | Mejora demostrada | Mejora sin demostrar | No mejora |
| --- | --- | --- | --- |
| **Ningún dato sirve** (600 de cada uno) | | | |
| No hay tendencias | 33 (5,5 %) | 300 | 267 |
| Hay tendencias, pero los datos son de otro mercado | 18 (3,0 %) | 255 | 327 |
| **Un dato sirve** (200 de cada uno) | | | |
| Distingue algo las señales buenas | 42 (21,0 %) | 116 | 42 |
| Las distingue mucho | 90 (45,0 %) | 88 | 22 |
| **Casos aparte** (200 de cada uno) | | | |
| La fuerza de las tendencias va por épocas de unos meses | 9 (4,5 %) | 95 | 96 |
| Un dato las distingue mucho, y desde 2023 engaña al revés | 12 (6,0 %) | 82 | 106 |

«Algo» quiere decir que, si las señales se ordenan por ese dato, el tercio mejor gana en promedio 1,5 veces lo que arriesga, y el peor, 0,2. «Mucho», 2,0 y 0,1. El modelo no sabe cuál es el dato bueno: tiene que descubrirlo.

- **Si ningún dato sirve, la suerte pasa entre 3 y 6 de cada 100 veces.** Con el margen de error, la cifra real está entre 4 y 8 sin tendencias, y entre 2 y 5 con datos de otro mercado. No se puede asegurar que sea menos de 5.
- **Pasar por suerte no alcanza para entrar al sistema.** De esas 33 mejoras sin tendencias, 19 perdían dinero y se quedarían en la segunda pregunta.
- **Si un dato sirve, lo más común es no poder demostrarlo.** Se demuestra 21 de cada 100 veces si distingue algo, y 45 si distingue mucho.
- **«Mejora sin demostrar» no es una buena noticia por sí sola.** Sale cerca de la mitad de las veces aunque nada sirva.
- **Si las tendencias van por épocas,** un dato como la racha podría saber algo. En la práctica el modelo no lo aprovecha: en promedio la cuenta no mejora.
- **Si la relación se invierte,** las reglas lo aprueban 6 de cada 100 veces, como si fuera suerte.

**Por qué dos condiciones contra la suerte.** Cada una por separado deja pasar de más. Sin tendencias, el intervalo solo aprueba 11,0 de cada 100, y los giros solos, 6,3. Con datos de otro mercado, 6,8 y 5,5. Juntos, 5,5 y 3,0. Las condiciones 3 y 4 cambiaron una sola decisión en los 2.000 mercados: están por si el mercado real se comporta distinto.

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
- **Moneda o momento:** qué pasa si las notas de las señales que se encienden a la misma hora se reparten al azar entre ellas. Dice si el modelo distingue una moneda de otra, o solo un momento de otro.
- **Riesgo de cada cuenta:** el pedido y el concedido, el que estuvo abierto en promedio, el dinero invertido, las horas sin nada abierto, las compras que redujo el tope, y las señales que se perdieron por nota cero o por falta de espacio.
- **Aprendizaje de cada mes:** con cuántas operaciones cerradas aprendió, cuántas seguían abiertas y desde cuándo, cuántos puntos dio cada dato, y a cuántas señales les faltó alguno.
- **Memoria contra aprendizaje:** los mismos aciertos en las señales con que aprendió y en las nuevas.
- **Las mismas notas en la cuenta de BTC y ETH.** Es la que más interesa mejorar, pero tiene 52 operaciones en estos meses. Con tan pocas no se puede demostrar nada.

## Qué queda fuera, a propósito

- **Las señales que ya venían encendidas** cuando la moneda entró a la lista. Es la objeción más fuerte de ChatGPT a la ronda 2, y puede valer una ronda propia. Meterla ahora sería cambiar dos cosas a la vez.
- **Decidir con los aciertos.** ChatGPT propuso medir directamente si las mejores notas ganan más, sin pasar por la cuenta. Se compararon 20 formas de decidir con la propuesta, 17 de ellas con los aciertos, en unos 75 mercados inventados de cada clase. Con la misma cantidad de falsos aprobados, ninguna detectó más. En los 2.000 mercados de la tabla se repite: si los aciertos reemplazan a los giros, la suerte pasa casi igual (48 contra 51 de 1.200), y un dato que sirve se demuestra menos (92 contra 132 de 400). Por eso los aciertos solo se informan.
- **Aprender solo de los últimos 24 meses.** Si la relación entre los datos y la ganancia es estable, se pierde parte de la mejora (0,10 de Sharpe contra 0,15 cuando un dato distingue mucho). Si a mitad de camino se invierte, se gana (+0,06 contra −0,08). No hay forma de saber cuál será el caso, y se escogió toda la historia.
- **Un modelo de árboles.** Mejoró menos que este (0,13 contra 0,19 de Sharpe): con pocos ejemplos, lo sencillo aprende mejor.
- **Aprender con más monedas que las 30.** Casi duplicar los ejemplos no mejoró nada (0,19 en los dos casos). Como las monedas se mueven juntas, una más repite en buena parte lo que ya se sabía.
- **Bajar datos de 2017 a 2019.** Permitiría examinar los 71 meses. La mejora de un dato que distingue mucho se demostraría 42 de cada 100 veces, y no 37. Es poco para otra descarga y otra ronda de auditorías.
- **Flujo de órdenes, futuros y noticias.** Entran en las rondas 4 y 5, con este mismo procedimiento.

Las tres comparaciones de árboles, monedas y años se hicieron con la primera versión del programa de ensayo, que no usaba los meses de 2019. No se repitieron, porque ese error afecta por igual a los dos lados de cada comparación.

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
| Racha | Promedio del resultado de las últimas 20 operaciones que cerraron antes de `t` |

**Sobre los datos**

- **La amplitud cuenta señales, no posiciones.** Cuenta también la moneda que ya salió por su stop y la que venía encendida desde antes de entrar en la lista. Si varias se encienden a la misma hora, todas cuentan para todas.
- **El ATR** es el de la ronda 2: los 14 días completos anteriores. Un día en que la moneda todavía no tenía ATR no entra en la mediana.
- **Qué operaciones enseñan y forman la racha:** todas las señales de la lista desde enero de 2020, cada una como si se operara sola y con los costos normales, aunque el modelo le haya puesto cero o a la cuenta no le quedara espacio. Si aprendiera solo de lo que compró, nunca sabría si se equivocó al descartar una.
- **Resultado de una operación:** su ganancia con costos, entre lo que planeaba arriesgar. Para aprender y para la racha se limita a entre −2 y +5.
- **Orden de la racha:** por hora de cierre. Una que cierra en la misma hora de la señal no cuenta. Si dos cierran a la vez, va primero la que se encendió primero, y si también coinciden, la de mejor puesto.
- **Una moneda con menos de 90 días** usa los que tenga, en el cambio de precio, en la raíz y en las medianas. La lista exige al menos 60.
- **En las variantes,** 24 y 36 días cambian también la `s` del impulso largo. Un tope de 4 o de 6 cambia lo que se aprende y también la racha.

**Sobre el modelo**

- `Z` son los siete datos de cada señal con que se aprende. A cada uno se le resta su media y se divide entre su desviación poblacional (se divide entre `n`), las dos de esas mismas señales, y se limita a entre −3 y +3.
- `y` es el resultado de esas señales, ya limitado.
- `puntos = (ZᵀZ + 300 I)⁻¹ Zᵀ (y − media de y)`. `I` es la matriz identidad de 7 × 7.
- El pronóstico de una señal es la suma de sus siete datos, ajustados igual, por los puntos.
- **Nota:** 100 por la parte de las señales con que se aprendió que tienen un pronóstico menor, más la mitad de las que lo tienen igual. Si el modelo no distingue nada, todas sacan 50.
- **Riesgo:** 1 % entre 30, por la nota entre 50. El tope total de 1 %, las compras simultáneas y la parada son los de la ronda 2.

**Cuando algo falta o no tiene sentido**

- **Falta un dato.** Solo se espera con la racha, en las primeras semanas de 2020: necesita cinco operaciones cerradas. Esa señal recibe un 50 y no se usa para aprender. Se informa cuántas fueron.
- **El programa se detiene, sin mostrar nada,** si un dato da infinito, si una señal queda sin nota, si una operación cerrada no tiene resultado, si un mes tiene menos de 200 ejemplos, si a una cuenta le falta un día, o si se movió sin variar y su Sharpe no existe.
- **Sharpe:** el de la ronda 2, con sus mismas protecciones y su regla para una cuenta que no se mueve. Es la misma función en la decisión, los giros, las variantes, los costos y las ocho pruebas.

**Sobre las comparaciones**

- **Giros:** las señales de la lista que se encienden desde enero de 2022 van en orden de llegada, y las notas se corren `k` lugares. `k` va del 5 % al 95 % del número de señales.
- **Costos por 1,5:** se cambian en las dos cuentas. Las notas son las mismas.
- **Aciertos:** se usa el resultado limitado de cada señal, como si se operara sola. Las que siguen abiertas al final no cuentan.
- **Notas repartidas en la misma hora:** 200 repartos, con la semilla 0. Una señal que se encendió sola conserva su nota.
- **Las notas en BTC y ETH:** ahí lo normal es 0,25 % por operación, para que una nota de 100 no pase del 0,5 % que se arriesgó en la ronda 2.

**Sobre los mercados del ensayo**

Son los de `ensayo_ronda2.mercado_inventado`. Cuando un dato distingue, la fuerza de las tendencias depende de un dato `z`: `0,027 × máx(0, 1 + z)` si distingue mucho, y `0,032 × máx(0, 1 + z / 2)` si distingue algo. `z` cambia despacio, con una memoria de 60 días, mitad común y mitad propio de cada moneda. El modelo lo ve en el lugar del volumen, y no sabe que es el bueno.

- **Datos de otro mercado:** el mercado es el del dato que distingue mucho. Pero cada señal recibe los siete datos de otro, inventado aparte, a la misma hora y en la moneda con el mismo puesto entre las que siguen vivas en su lista. Cambian como cambian los de verdad, y no saben nada de la señal. Su semilla es la misma más 1.000.000.
- **Por épocas:** la fuerza es `0,035 × máx(0, 1 + 0,9 × w)`. `w` es igual para todas las monedas y tiene una memoria de 120 días.
- **Se invierte:** desde enero de 2023 la fuerza es `0,027 × máx(0, 1 − z)`.
- **Semillas:** la tabla usa las 80.000 a 80.599. Las que sirvieron para diseñar y comparar son menores: la última es la 71.079. Las 90.000 a 90.399 quedan reservadas para el ensayo del programa definitivo, y nadie las corre antes.

## Anexo: las ocho pruebas en esta ronda

Solo se usan si la mejora se demuestra, la cuenta gana dinero y su Sharpe supera al de BTC y ETH. Los límites son los de la ronda 2 (`HIPOTESIS_RONDA2.md`). Se escriben ahora para no tener que decidir nada después de ver un resultado. El programa puede esperar hasta que haga falta.

Todas las cuentas empiezan el 1 de enero de 2022 con 20.000 USDT y terminan el 30 de noviembre de 2025. **La nota es parte de la señal:** se calcula una vez, con los costos normales, y la acompaña a donde vaya. Solo la prueba 7 vuelve a entrenar el modelo.

| N.º | Prueba | Cómo se aplica aquí |
| --- | --- | --- |
| 1 | Costos | Las notas no cambian: ni con costos por 1,5, ni con los stops al mínimo, ni en las 1.000 mezclas |
| 2 | Datos nuevos | 2022 y 2023 contra 2024 y 2025, con cuenta nueva en cada tramo. Cada mes usa el modelo que le toca, que aprendió de todo lo anterior |
| 3 | Contra el azar | El círculo son estos 47 meses. Cada señal lleva a la nueva fecha su duración, su puesto y su nota |
| 4 | Contra comprar y mantener | Los dos rivales empiezan también el 1 de enero de 2022 |
| 5 | Intervalo de confianza | 47 meses en lugar de 71, con los mismos bloques de seis |
| 6 | Corrección por intentos | 47 variantes. En la parte b), las 27 anteriores se corren otra vez con cuenta nueva desde el 1 de enero de 2022, y sus señales conocen la historia anterior. No suman intentos: son las mismas en otro período |
| 7 | Sensibilidad | Las ocho variantes de la ronda 2: 480 y 240 velas, stop y número de monedas. En cada una el modelo aprende otra vez, con las señales y la lista de esa variante |
| 8 | Tipo de mercado | Igual, con estos 47 meses |

**Por qué en la 3 la nota no se calcula de nuevo.** Una señal movida ya no es una ruptura de verdad, y sus siete datos no dirían nada. Algunas llegan a una fecha anterior con una nota que se calculó después. No es usar el futuro para ganar: esa cuenta no pretende ser posible, solo sirve para comparar.

**Aprobar las ocho es muy difícil.** Con 47 intentos y 47 meses, la 6a exige un Sharpe anual de cerca de 1,9. El mejor que se ha visto en el proyecto es 1,38, el de BTC y ETH en la ronda 2. Si un modelo ayuda y se queda aquí, la respuesta no es bajar el límite, sino juntar evidencia nueva.

## Orden de trabajo

1. ChatGPT critica estas reglas. *La primera propuesta ya pasó por aquí; falta que revise esta.*
2. Claude corrige o responde.
3. Kaiser las aprueba y las sube a GitHub. Esa fecha demuestra que son anteriores a los resultados.
4. Claude programa los datos, el modelo y el riesgo por señal, con sus pruebas, y corrige las observaciones B25 a B29. El riesgo de cada señal entra al motor como un dato más, sin cambiarle el código al vuelo como hace el programa de ensayo. Antes de seguir, el programa pasa dos controles con mercados inventados:
   - Da lo mismo que `exploracion_ronda3.py`, mercado por mercado, en los primeros 40 de cada escenario.
   - En 800 nuevos, 400 sin tendencias y 400 con datos de otro mercado, salen como máximo 29 *mejoras demostradas* en cada grupo de 400. Es una alarma, no una garantía: si la suerte pasara 5 de cada 100 veces, la pasaría 98 de cada 100; si pasara 10, solo 4. Si salta, se busca la causa. Cambiar un límite obliga a volver al paso 1.
5. ChatGPT audita, antes de que nadie vea un resultado.
6. Claude corre todo una sola vez, con el procedimiento de la ronda 2: primero se guarda y después se muestra.
7. ChatGPT intenta tumbarlo.
