# Reglas de la ronda 3: un modelo que califica las señales

**Estado:** propuesta del 28 de diciembre de 2026, sin aprobar. Falta la crítica de ChatGPT y la aprobación de Kaiser. Nadie ha calculado una sola nota con datos reales: todo lo que dice este archivo sobre el modelo sale de mercados inventados.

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

En promedio se arriesga más o menos lo mismo que sin modelo. Así, si la cuenta mejora, es porque el modelo repartió mejor, y no porque apostó más.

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

**El modelo no sabe qué moneda es, ni su puesto por volumen.** En la ronda 2 ya vimos que BTC y ETH rindieron más. Decírselo sería usar dos veces el mismo resultado.

## El modelo

Es una suma de puntos. Cada dato suma o resta según su valor, y el modelo aprende de las señales pasadas cuántos puntos da cada uno. Se llama regresión lineal con freno.

El freno evita que se entusiasme con pocos ejemplos: es como agregarle 300 señales en las que ningún dato importó.

**Cuándo aprende.** El día 1 de cada mes a las 00:00 UTC vuelve a aprender desde cero, con todas las operaciones de la lista desde enero de 2020 que ya se cerraron. Una operación abierta no cuenta, porque todavía no se sabe cómo termina. Con eso califica todas las señales del mes.

**Con qué monedas aprende.** Con las 30 de la ronda 2. Esa versión se descartó como forma de repartir el dinero, pero sirve para dar ejemplos: son 1.041 operaciones, y con BTC y ETH solo hay 74.

**En qué período se examina.** De enero de 2022 a noviembre de 2025: 47 meses y unas 680 operaciones. Los años 2020 y 2021 solo sirven para aprender. En enero de 2022 el modelo empieza con unas 350 operaciones cerradas.

## Cómo se decide

Se comparan dos cuentas de 20.000 USDT simulados que empiezan el 1 de enero de 2022, con las mismas señales y los mismos costos. En una, cada señal arriesga según su nota. En la otra, todas arriesgan lo normal.

| Resultado | Condiciones | Qué pasa |
| --- | --- | --- |
| **Mejora demostrada** | El Sharpe con notas es mayor, y además se cumplen las cuatro condiciones de abajo | El modelo entra al sistema |
| **Mejora sin demostrar** | El Sharpe con notas es mayor, pero falta alguna condición | No se acepta. Pasa a la ronda 4 como candidato, con datos nuevos |
| **No mejora** | Cualquier otro caso | Estos siete datos se descartan para calificar señales. La ronda 4 prueba con otros, de la misma forma |

Las cuatro condiciones:

1. **No depende de unos pocos meses.** El intervalo del 95 % de la diferencia de Sharpe queda por encima de cero. Es el mismo cálculo de la ronda 2.
2. **Las notas saben algo.** El Sharpe con las notas en su lugar supera al de al menos 97,5 de cada 100 giros (ver abajo).
3. **Aguanta costos más altos.** Con costos por 1,5, la cuenta con notas también tiene mejor Sharpe que la otra.
4. **No depende de un número exacto.** La mejora sigue siendo positiva en las diez variantes de la tabla de más abajo.

**BTC y ETH.** Aunque la mejora se demuestre, la cuenta de 30 monedas con notas solo reemplaza a la de BTC y ETH como vara si también tiene mejor Sharpe en estos 47 meses. En ese caso se le aplican las ocho pruebas de la ronda 2, con los mismos límites. El examen final sigue cerrado mientras no las apruebe todas.

### La prueba de los giros

¿Y si el modelo solo tuvo suerte? Se ponen las señales en orden y se corren las notas, como si formaran un círculo: cada señal recibe la nota que le tocaba a otra, siempre a la misma distancia. Las notas son las mismas y en el mismo orden, pero ya no corresponden a su señal.

Se prueban todas las distancias posibles, menos el 5 % de cada extremo: unos 600 giros. Si las notas sirven, en su lugar correcto deben ganarle a casi todos.

### Qué tan bien decide

Estas reglas se corrieron completas en mercados inventados que no se usaron para escogerlas. Cada fila tiene 200. Se repite con `python exploracion_ronda3.py`, y el detalle de cada mercado está en `resultados/exploracion_ronda3.json`.

| En esos mercados | Mejora demostrada | Mejora sin demostrar | No mejora |
| --- | --- | --- | --- |
| No hay tendencias, y ningún dato sirve | 8 | 107 | 85 |
| Hay tendencias, pero los datos están cambiados de señal | 4 | 81 | 115 |
| La fuerza de las tendencias va por épocas de unos meses | 11 | 86 | 103 |
| Un dato distingue algo las señales buenas | 33 | 120 | 47 |
| Un dato las distingue mucho | 73 | 92 | 35 |

«Algo» quiere decir que el tercio mejor de las señales gana en promedio 1,5 veces lo que arriesga, y el peor, 0,2. «Mucho», 2,0 y 0,1.

Tres lecturas:

- **Si nada sirve, la suerte pasa entre 2 y 6 de cada 100 veces.**
- **Si un dato sirve, lo más común es no poder demostrarlo.** Se demuestra 17 de cada 100 veces si distingue algo, y 37 si distingue mucho.
- **«Mejora sin demostrar» no es una buena noticia por sí sola.** Sale cerca de la mitad de las veces aunque nada sirva.

**Por qué dos condiciones contra la suerte.** Cada una por separado deja pasar de más. Cuando las tendencias van por épocas, el intervalo por sí solo aprueba 10 de cada 100, porque en 47 meses caben apenas ocho bloques de seis meses. Los giros por sí solos aprueban 9. Juntos, entre 5 y 6. En estos ensayos las condiciones 3 y 4 no cambiaron ninguna decisión: están por si el mercado real se comporta distinto.

## Variantes

Cada número escogido se cambia 20 % abajo y arriba, de a uno. Sirven para comprobar la condición 4, y ninguna se puede escoger después.

| Número | Principal | Variantes |
| --- | --- | --- |
| Días del impulso corto, del de BTC y del volumen | 30 | 24 y 36 |
| Días del impulso largo y de la volatilidad | 90 | 72 y 108 |
| Operaciones de la racha | 20 | 16 y 24 |
| Freno | 300 | 240 y 360 |
| Tope de ganancia al aprender | 5 veces el riesgo | 4 y 6 |

**Intentos.** El registro tiene 27 variantes. Esta ronda suma 12: la principal, las diez de la tabla y las mismas notas en la cuenta de BTC y ETH. Quedan 39.

## Qué se informa sin decidir nada

- **Las mismas notas en la cuenta de BTC y ETH.** Es la que más interesa mejorar, pero tiene 52 operaciones en estos meses. Con tan pocas no se puede demostrar nada.
- **Cuántos puntos dio cada dato** y cuánto cambiaron de un mes a otro.
- **Memoria contra aprendizaje:** qué tanto acierta el modelo en lo que ya vio y en lo nuevo.

## Qué queda fuera, a propósito

- **Las señales que ya venían encendidas** cuando la moneda entró a la lista. Es la objeción más fuerte de ChatGPT a la ronda 2, y puede valer una ronda propia. Meterla ahora sería cambiar dos cosas a la vez.
- **Un modelo de árboles.** En 200 mercados inventados mejoró menos que este (0,13 contra 0,19 de Sharpe): con pocos ejemplos, lo sencillo aprende mejor. En esos mercados la relación era pareja, que es lo que mejor ve un modelo sencillo. Se puede volver a mirar cuando haya más datos.
- **Aprender con más monedas que las 30.** En mercados inventados, casi duplicar los ejemplos no mejoró nada (0,19 de Sharpe en los dos casos). Como las monedas se mueven juntas, una más repite en buena parte lo que ya se sabía.
- **Bajar datos de 2017 a 2019.** Permitiría examinar los 71 meses. En mercados inventados con un dato que distingue mucho, la mejora se demostraría 42 de cada 100 veces, y no 37. Es poco para otra descarga y otra ronda de auditorías.
- **Flujo de órdenes, futuros y noticias.** Entran en las rondas 4 y 5, con este mismo procedimiento.

## Qué se espera

Lo más probable es que no se demuestre una mejora. Los datos que salen del precio son los más conocidos, y con unas 680 operaciones hay poco para probarlo. Aun así la ronda sirve: deja listo y auditado el procedimiento con el que después se miden los datos nuevos.

## Puntos débiles

- **Es difícil que se note una mejora real.** Está en la tabla de arriba.
- **El período ya se vio.** Quien escogió los siete datos conoce los resultados de las rondas 1 y 2. No se miró su relación con las ganancias, pero la evidencia independiente sigue siendo el examen final.
- **Las monedas se mueven juntas.** 680 operaciones no son 680 casos independientes. Los giros lo tienen en cuenta, porque conservan el orden de las notas.
- **Los mercados inventados son más simples que el real.** Ahí la relación entre el dato y la ganancia no cambia con los años. En el mercado real puede cambiar, y entonces el modelo aprendería algo viejo.
- **La cuenta de 30 monedas parte de atrás.** De 2022 a 2025 su Sharpe fue de 0,53, y el de BTC y ETH, de 0,95. Aunque las notas ayuden, alcanzar a BTC y ETH es difícil.

## Decisiones que no tienen una única respuesta

1. Los siete datos.
2. Que la nota lleve el riesgo de cero al doble.
3. Exigir a la vez el intervalo y 97,5 de cada 100 giros.
4. Volver a aprender cada mes, desde cero y con toda la historia.
5. El freno de 300 y el tope de 5.
6. Usar 2020 y 2021 solo para aprender.

## Las cuentas, con detalle

Para quien las programe, las revise o las repita. `C` es el precio de cierre, `t` es la vela en que se enciende la señal, ya cerrada, y los días se cuentan hacia atrás desde `t`, de 24 en 24 horas.

| Dato | Fórmula |
| --- | --- |
| `s` | Desviación de los 30 últimos cambios diarios, `ln(C(t − j días) / C(t − (j + 1) días))`, con `j` de 0 a 29 |
| Impulso corto | `ln(C(t) / C(t − 30 días)) / (s × √30)` |
| Impulso largo | `ln(C(t) / C(t − 90 días)) / (s × √90)` |
| Impulso de BTC | El impulso corto de BTC en `t` |
| Amplitud | Monedas de la lista del mes con la señal encendida en `t`, incluida esta, entre el número de monedas de la lista |
| Volatilidad | `ln(v(t))` menos el logaritmo de la mediana de `v` en los últimos 90 días, con un valor por día. `v` es el ATR diario entre el precio |
| Volumen | `ln` de los USDT movidos en las últimas 24 horas, entre la mediana de los 30 tramos de 24 horas anteriores |
| Racha | Promedio del resultado de las últimas 20 operaciones de la lista que cerraron antes de `t` |

- **Resultado de una operación:** su ganancia con costos, entre lo que planeaba arriesgar. Para aprender y para la racha se limita a entre −2 y +5. No depende de la nota ni del tamaño de la compra.
- **Una moneda con menos de 90 días** usa los que tenga. La lista exige al menos 60.
- **Aprender:** cada dato se resta de su media y se divide entre su desviación, las dos de las señales con que se aprende, y se limita a entre −3 y +3. Los pesos hacen mínima la suma de los errores al cuadrado más 300 veces la suma de los pesos al cuadrado.
- **Nota:** 100 por la parte de las señales con que se aprendió que tienen un pronóstico menor que la nueva.
- **Riesgo:** 1 % entre 30, por la nota entre 50. El tope total de 1 %, las compras simultáneas y la parada son los de la ronda 2.
- **Giros:** las señales de la lista que se encienden desde enero de 2022 van en orden de llegada, y las notas se corren `k` lugares. `k` va del 5 % al 95 % del número de señales.
- **Mercados del ensayo:** los de `ensayo_ronda2.mercado_inventado`, donde la fuerza de las tendencias depende de un dato `z`: `0,027 × máx(0, 1 + z)` cuando el dato distingue mucho, y `0,032 × máx(0, 1 + z / 2)` cuando distingue algo. `z` cambia despacio, con una memoria de 60 días, mitad común y mitad propio de cada moneda. El modelo lo ve en el lugar del volumen, y no sabe que es el bueno. Para cambiar los datos de señal se usan los mismos mercados del último caso, y todos los datos se corren juntos una distancia al azar. En los de épocas la fuerza es `0,035 × máx(0, 1 + 0,9 × w)`: `w` es igual para todas las monedas y tiene una memoria de 120 días.
- **Costos por 1,5:** se cambian en las dos cuentas. Las notas son las mismas.
- **Las notas en BTC y ETH:** ahí lo normal es 0,25 % por operación, para que una nota de 100 no pase del 0,5 % que se arriesgó en la ronda 2.

## Orden de trabajo

1. ChatGPT critica estas reglas.
2. Claude corrige o responde.
3. Kaiser las aprueba y las sube a GitHub. Esa fecha demuestra que son anteriores a los resultados.
4. Claude programa los datos, el modelo y el riesgo por señal, con sus pruebas, y corrige las observaciones B25 a B29. Después corre el programa completo en 400 mercados inventados donde ningún dato sirve: 200 sin tendencias y 200 con los datos cambiados de señal. Si en más de 29 sale *mejora demostrada*, se corrige antes de seguir. Son 5 de cada 100, más el margen del azar.
5. ChatGPT audita, antes de que nadie vea un resultado.
6. Claude corre todo una sola vez y escribe el veredicto.
7. ChatGPT intenta tumbarlo.
