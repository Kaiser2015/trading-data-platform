# ChatGPT, crítica de las reglas de la ronda 3 (28 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b32747a166c8191a32c829b6225429f>. Revisó la versión `32cc967`. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobadas.** Encontró trece problemas, cuatro de gravedad alta. También buscó si el modelo usa información del futuro al aprender o al calificar: cambió los precios de un mercado inventado después de una fecha y nada de lo anterior se movió. Da por resueltos los tres hallazgos del veredicto de la ronda 2.

Claude repitió los trece con mercados inventados, y las cifras coinciden. **Tiene razón en todos.** La segunda propuesta está en `docs/HIPOTESIS_RONDA3.md`. Ningún cálculo tocó `datos/`.

## Los trece hallazgos

| N.º | Hallazgo | Comprobación | Qué cambia |
| --- | --- | --- | --- |
| R3R-01, alta | Las reglas pueden dejar entrar un modelo que pierde dinero | Se repite: en el mercado 70011 el Sharpe pasa de −0,43 a −0,21, cumple las cuatro condiciones y termina con 19.304 USDT. En los 1.000 mercados hubo seis casos | **Corregido.** Ahora son dos preguntas: si el modelo ayuda, y si entra al sistema. Para entrar tiene que ganar dinero, también con costos por 1,5, y sin que salte la parada |
| R3R-02, alta | El ensayo de datos cambiados de señal usa datos de fechas posteriores | Se repite: en el 70106, los 373 ejemplos de enero de 2022 llevaban datos de 2022 o después | **Corregido.** Se reemplaza por datos de otro mercado inventado, medidos a la misma hora que la señal. En 76 mercados donde se corrieron los dos, cada uno aprobó 2. En los 600 nuevos, el de reemplazo aprueba 18 (3,0 %) |
| R3R-03, alta | El programa de ensayo pierde la historia de octubre a diciembre de 2019 | Se repite: el impulso largo de M03 pasa de 0,74 a −0,06, y el 1 de enero de 2020 contaba 1 señal encendida donde había 13. En ese mercado cambia el dato en 41 de los 419 ejemplos | **Corregido.** La historia empieza en octubre de 2019, y las señales que cuentan, en enero de 2020 |
| R3R-04, media | Los giros no conservan toda la dependencia entre señales | Cierto: en el 70011, 207 de 867 señales comparten hora con otra | **Corregido el texto,** que decía lo contrario. El control propuesto, que mueve juntas las señales de cada hora, da casi lo mismo: con él la suerte pasaría 50 veces de 1.200, y con los giros, 51. Por eso no se agrega. El otro, repartir las notas dentro de la misma hora, se informa siempre |
| R3R-05, media | En el escenario por épocas los datos pueden saber algo | Es posible. En la práctica el modelo no lo aprovecha: en 200 mercados nuevos la cuenta no mejoró en promedio (−0,01 de Sharpe) | **Corregido.** Ya no se cuenta entre los que miden la suerte. Y hay un escenario nuevo, donde la relación se invierte en 2023 |
| R3R-06, media | El límite de 29 de 400 deja mucha incertidumbre, y juntar dos escenarios puede esconder un problema | Las probabilidades se repiten: 98 %, 47 %, 33 % y 4 % | **Corregido.** El límite es para cada escenario, con 400 mercados en cada uno, y las reglas dicen que es una alarma. Además, la suerte se mide ahora con 600 mercados por escenario, y no con 200 |
| R3R-07, media | Falta medir directamente si las notas aciertan, y cuánto arriesga cada cuenta | El riesgo pedido se repite: entre 0,79 y 1,10 de lo normal | **Corregido.** Las dos cosas se informan siempre. Decidir con los aciertos en lugar de los giros detecta menos: en 400 mercados donde un dato sirve, 92 contra 132, con casi los mismos aprobados por suerte (48 y 51 de 1.200) |
| R3R-08, media | Datos infinitos, empates y muestras vacías | Se repite: un infinito daba nota 0, una muestra vacía daba una nota indefinida que borraba la señal sin avisar, y un modelo sin opinión ponía 0 a todas | **Corregido.** Lo que no tiene sentido detiene el programa, y los empates sacan 50 |
| R3R-09, alta | Las ocho pruebas no dicen cómo se aplican a un modelo que aprende cada mes | Cierto | **Corregido.** Hay un anexo, prueba por prueba. La cuenta llega a 47 intentos, como calculó ChatGPT |
| R3R-10, media | Las fórmulas de los siete datos se pueden leer de varias formas | Cierto. Las que describe son las del programa | **Corregido.** Están escritas una por una, con sus casos |
| R3R-11, baja | La cuenta del modelo no estaba completa | Cierto: faltaba decir que al resultado se le resta su media, y qué desviación se usa | **Corregido** |
| R3R-12, media | El Sharpe del programa de ensayo no tenía las protecciones de la ronda 2 | Se repite: un residuo de 0,000000000004 USDT daba un Sharpe de 6,04 | **Corregido.** Usa la misma función que la ronda 2 |
| R3R-13, baja | «Estos siete datos se descartan» concluye de más | Cierto | **Corregido.** Se descarta la combinación, no cada dato |

## Otras observaciones

- **Aprender solo de operaciones cerradas inclina los ejemplos hacia las pérdidas.** Cierto. Está en los puntos débiles, y cada mes se informa cuántas señales seguían abiertas.
- **El intervalo no vuelve a entrenar el modelo.** Cierto, y ahora lo dicen las reglas.
- **El riesgo de cada señal debería ser un dato del motor,** y no un cambio en su código. Así se hará en el programa definitivo.
- **Todas las variantes quedan en el registro, con sus rendimientos diarios, y ninguna reemplaza a la principal.** Ya está escrito.

## Lo que se decidió distinto

- **Demostrar que la suerte pasa menos de 5 de cada 100 veces** (como máximo 12 de 400). No se exige. En el ensayo pasa 5,5 y 3,0, y para bajar de ahí habría que perder capacidad de reconocer un modelo útil: con giros de 99 y no de 97,5, un dato que distingue mucho se demostraría 39 de cada 100 veces, y no 45. Se deja como está, y las reglas dicen la cifra y su margen.
- **Conservar los giros de los datos como comprobación adicional.** Se quitan: el control nuevo mide lo mismo sin usar fechas posteriores.

## El ensayo nuevo

Son 2.000 mercados con semillas que no se habían usado. La primera propuesta tenía 1.000.

| En esos mercados | Primera propuesta | Segunda |
| --- | --- | --- |
| No hay tendencias | 8 de 200 (4,0 %) | 33 de 600 (5,5 %) |
| Los datos no son los de la señal | 4 de 200 (2,0 %) | 18 de 600 (3,0 %) |
| Por épocas | 11 de 200 (5,5 %) | 9 de 200 (4,5 %) |
| La relación se invierte en 2023 | | 12 de 200 (6,0 %) |
| Un dato distingue algo | 33 de 200 (16,5 %) | 42 de 200 (21,0 %) |
| Un dato distingue mucho | 73 de 200 (36,5 %) | 90 de 200 (45,0 %) |

Son mercados distintos, y las diferencias entre las dos columnas caben en el azar del sorteo.

## Cómo se comprobó

- `tests_ronda3.py` es nuevo, con 15 pruebas. Los siete datos se calculan otra vez desde las velas, con un código aparte que sigue solo el documento, y coinciden.
- Se plantaron 39 errores en el programa, de a uno, entre ellos varios de los que encontró ChatGPT. Las pruebas detectan 38. El otro es dividir entre `n − 1` y no entre `n` al normalizar, y no cambia ninguna nota.
- La cuenta con notas coincide hora por hora con la segunda versión del motor, en dos mercados y con dos niveles de costos.
- Las pruebas pasan con las dos versiones de pandas, y sin numba.
