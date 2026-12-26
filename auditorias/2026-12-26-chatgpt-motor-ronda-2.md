# ChatGPT, auditoría del motor de la ronda 2 (26 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b2fda01d6ec8191a1690e7beb6cbbe0>. Revisó la versión `978c4a8`, sin correr la estrategia con datos reales. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobado.** Diez hallazgos: dos de gravedad alta, seis de gravedad media y dos de gravedad baja. También confirmó que la contabilidad, los costos, el tamaño de las compras, el tope de riesgo y la parada funcionan, y que no se usan datos del futuro.

Claude repitió cada ejemplo antes de responder. **Los diez tienen razón.** Nueve son correcciones del programa y están hechas. El H06 cambia un límite de las reglas, y Kaiser lo aprobó el mismo día.

| N.º | Hallazgo | Gravedad | Comprobación | Respuesta |
| --- | --- | --- | --- | --- |
| H01 | Una moneda que sube exactamente 5 veces se daba por perdida, por redondeo | Alta | Se repite con sus cuatro ejemplos, como 0,57 → 2,85 | **Corregido.** `monedas.supera` no confunde una igualdad con una superación |
| H02 | Descartar una vela imposible podía esconder un stop | Alta | Se repite: 19.999,82 en lugar de 19.993,33 | **Corregido.** Una sola vela imposible detiene la descarga y no deja datos que se puedan validar. Solo se quitan las copias idénticas en todo |
| H03 | Los límites de ±5 % y 0,2 % fallaban por redondeo | Media | Se repite: un mes de +5 % exacto contaba como subida | **Corregido.** Los límites de las reglas se comparan con `supera`, `al_menos` o `riesgo.alcanza` |
| H04 | Un puesto vacío compraba la última moneda de la tabla | Media | Se repite con su ejemplo de dos meses | **Corregido.** Un mes sin monedas detiene la validación. También una señal corrida a un puesto que no existe. El motor rechaza señales sin moneda |
| H05 | Las señales corridas que cruzan el final no se vendían | Media | Se repite: 19.999,87 en lugar de 19.999,74 | **Corregido.** Se venden en la apertura de la última hora, con comisión y deslizamiento |
| H06 | La prueba 3 deja pasar demasiadas reglas sin ventaja | Media | 27 de 200, el 13,5 % | **Corregido.** Kaiser aprobó exigir 995 calendarios superados, y no 950 |
| H07 | El rival compraba a un precio que no existía | Media | Se repite: ganaba 0 en lugar de 9.940,09 | **Corregido.** Espera a la primera hora del mes en que operan todas las monedas que debe comprar o vender |
| H08 | El registro no decía con qué listas se hizo la validación | Media | Se repite: dos listas distintas, un solo experimento | **Corregido.** Cada fila guarda la huella de las listas completas, y la del código de las pruebas con sus límites |
| H09 | El ensayo trataba distinto las horas sin operaciones en cada ronda | Baja | Se repite | **Corregido.** Las dos rondas usan las mismas velas |
| H10 | El informe de un tramo incluía señales anteriores a su comienzo | Baja | Se repite con sus señales en las horas 0, 2 y 6 | **Corregido.** Quedan marcadas como `anterior`, aparte de las rechazadas |

Cada corrección tiene al menos una prueba que falla con el código anterior. `tests_ronda2.py` pasa de 75 a 87.

## Dónde la respuesta va más allá, o por otro camino

- **H02.** ChatGPT pide una política aparte para los errores que solo afectan el volumen, porque el precio puede servir. No la hay: cualquier vela imposible detiene la descarga. Es más estricto, y no cuesta nada, porque en los datos de Kaiser no apareció ninguna.
- **H04.** ChatGPT propone que el rival quede en efectivo en un mes sin monedas. El programa se detiene antes de llegar ahí. Las reglas no dicen qué hacer en ese caso, y decidirlo a mitad de una validación sería improvisar.
- **Horas que faltan.** ChatGPT mostró que `armar_mercado` podía correr los precios de lugar si le llegaba una tabla incompleta. No era un hallazgo, pero ahora la rechaza.
- **Frases demasiado fuertes.** `DETALLES_RONDA2.md` decía que en los mercados inventados ninguna regla puede ganar, y que todos los casos dudosos perjudican a la estrategia. Se corrigieron las dos.

## H06: por qué 995

ChatGPT ofreció dos salidas: exigir 995 de 1.000, o comparar una medida que no dependa de la agitación del mercado. Claude probó las dos en 220 mercados inventados, 80 de ellos del primer ensayo (`resultados/exploracion_prueba3.json`). Comparar el Sharpe funciona, pero con 950 pasa por alto muchas ventajas reales, y con 900 da casi lo mismo que subir el límite a 995. Se escogió lo más sencillo, que cambia un solo número.

La comprobación se hizo como pidió ChatGPT, con mercados que no se usaron para escoger:

| Mercados nuevos | Superan a 950 (regla del 25 de diciembre) | Superan a 995 (regla nueva) |
| --- | --- | --- |
| 800 sin ventaja | 75 de 800 (9,4 %) | **23 de 800 (2,9 %)** |
| Los 200 sin ventaja del ensayo completo | 18 de 200 (9,0 %) | **6 de 200 (3,0 %)** |
| 200 con ventaja, con un Sharpe medio de 0,87 | 188 de 200 (94 %) | **164 de 200 (82 %)** |

El criterio se fijó antes de correrlos, como máximo 52 aprobados de 800 sin ventaja, y se cumple. En los 1.000 juntos la frecuencia es de 2,9 de cada 100, con un intervalo del 95 % de entre 2,0 y 4,1. El nivel intermedio, *mejora sin demostrar*, deja pasar 2 de 200, y antes 6.

También se consideró 996, que en estos mercados da casi lo mismo: 27 de 1.000 sin ventaja y 161 de 200 con ventaja. Se dejó 995 porque se fijó antes de correrlos.

El cambio completo, con lo que no garantiza, está al final de `docs/HIPOTESIS_RONDA2.md`.

## Qué cambia en los datos descargados

Nada. Kaiser corrió la descarga con la versión anterior, y Claude revisó el resultado sin correr la estrategia:

- **H01 y H03.** Con el código corregido, las 71 listas mensuales salen idénticas. En las 227 monedas que entraron alguna vez, la mayor subida de una vela a la siguiente es de 1,1 veces, muy lejos de 5.
- **H02.** Ninguna vela imposible. Lo único que se había quitado eran 2.232 copias idénticas de JUV, que nunca entró en una lista.
- **H04.** Todos los meses tienen 36 monedas.
- **H07.** Solo una moneda de una lista no operó en la primera hora de su mes: ERD, en septiembre de 2020. Tampoco operó en el resto del mes.

La validación exige que los datos vengan de esta misma versión del código, así que Kaiser repitió la descarga. Los datos salieron idénticos, byte por byte.

## Ensayo general

Las ocho pruebas se corren una sola vez con datos reales, y un error a mitad de camino dejaría un resultado a medias. Por eso Claude corrió el programa completo con la descarga de Kaiser y **precios inventados**: las mismas monedas, fechas, volúmenes, listas y horas sin operaciones. Terminó bien las cuatro veces, en cerca de un minuto. No dice nada del resultado real.

## Qué revisar en la próxima auditoría

Las diez respuestas y el cambio de la prueba 3. Si ChatGPT aprueba, siguen las ocho pruebas con datos reales.
