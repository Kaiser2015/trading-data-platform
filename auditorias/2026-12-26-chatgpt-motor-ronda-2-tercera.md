# ChatGPT, tercera auditoría del motor de la ronda 2 (26 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b30737a9e6481919e8f07f7b23fe7e1>. Revisó la versión `44d2e49`, sin correr la estrategia con datos reales. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobado.** Da por resueltos los seis puntos de la segunda auditoría, y confirma los datos, los ensayos y el límite de 995. Encontró tres problemas más y tres observaciones menores.

Claude repitió cada ejemplo y obtuvo las mismas cifras. **Los seis tienen razón, y los seis están corregidos.**

| N.º | Hallazgo | Gravedad | Comprobación | Respuesta |
| --- | --- | --- | --- | --- |
| R3-01 | El rival del 50 % podía quedar con casi todo invertido | Alta | Se repite: ganaba 957,07 | **Corregido.** Lo que no se puede vender cuenta dentro de la proporción. En ese ejemplo ya no compra nada, y el mejor rival gana 0 |
| R3-02 | El resultado de un rival cambiaba según qué otros se calcularan con él | Media | Se repite: 35.659,60 solo y 34.275,13 acompañado | **Corregido.** Cada proporción lleva su propia cuenta de lo que tiene y de lo que espera. Da lo mismo sola, con otras y entre las 1.001 |
| R3-03 | La revisión de lo guardado aceptaba una fracción de operación | Media | Se repite: 0,5 operaciones quedaban en cero | **Corregido.** `revisar_velas` exige un entero, antes de cualquier conversión. `separar_monedas` también se niega a convertir una fracción |
| B04 | Una descarga fallida dejaba autorizada la anterior | Baja | Se repite | **Corregido.** `origen.json` se borra al empezar, y solo vuelve a aparecer si todo termina bien |
| B05 | El extremo superior del intervalo de Sharpe podía quedar indefinido | Baja | Se repite | **Corregido.** Antes de entregar el informe se revisan todas sus cifras, también las que están dentro de listas |
| B06 | Las velas se ordenan antes de revisar si venían en orden | Baja | Se repite | **Escrito.** Cada fila trae su hora, así que ordenarlas no esconde nada. Queda como operación permitida en `docs/DETALLES_RONDA2.md` |

Cada corrección del código tiene al menos una prueba que falla con la versión anterior. `tests_ronda2.py` pasa de 94 a 102.

## R3-01 y R3-02: cómo quedó el rival

No hizo falta cambiar las reglas aprobadas. La cuarta ya decía que cada rival «invierte una proporción fija» y «deja el resto en efectivo». Era el programa el que no lo cumplía. En cada ajuste:

1. Lo que no opera en esa hora no se toca, y su valor ocupa parte de la proporción.
2. Las monedas de la lista que sí operan quedan todas iguales. A cada una le toca la proporción dividida entre todas las de la lista, o menos si lo que no se puede vender no deja para tanto.
3. Lo demás es efectivo. Ahí espera también la parte de una moneda de la lista que no se puede comprar todavía.

Dos ejemplos, sin costos, con 20.000 USDT:

- Quiere invertir el 30 % y ya tiene 2.000 en una moneda que dejó de operar y salió de la lista. Le quedan 4.000 para las de la lista, como en el ejemplo de ChatGPT.
- Quiere invertir el 60 % entre tres monedas, y le tocan 4.000 a cada una. Una no opera y vale 1.000. Las otras dos quedan en 4.000, y los 3.000 que le faltan a la primera esperan en efectivo.

Con esta regla, el ejemplo del R3-02 da 24.375,00 sin costos y 24.259,07 con ellos, de las tres maneras.

**Qué parte de esto ocurre en los datos reales.** En la primera hora de cada mes operan todas las monedas de la lista y todas las que el rival ya tenía, salvo las ocho que ChatGPT enumera, que no vuelven a operar. Ningún otro caso de los que describe esta regla se da con esos datos. Claude solo miró qué monedas operan y cuándo, sin precios.

**Cuánto pesa.** Cambia al rival en los dos sentidos. En los 200 mercados del ensayo, el mejor rival de la lista gana distinto en 104: más en 45 y menos en 59. En un ensayo general con las monedas de verdad y precios inventados, pasa de ganar 3.498 USDT a ganar 3.142.

## Por qué las pruebas no lo vieron, y qué cambió

ChatGPT tiene razón también en esto: la segunda versión del rival repetía la interpretación de la primera, y una prueba exigía el error.

- La segunda versión se escribió de nuevo, a partir de la regla y sin fórmulas. Prueba cantidades, hace las cuentas de cada compra y venta, y se queda con la mayor que cumple.
- `test_repartir_cumple_la_regla` no usa ninguna de las dos versiones. En 40.000 ajustes al azar comprueba lo que dice la regla: lo invertido no pasa de la proporción, lo que no opera no se toca, el dinero que falta son los costos y no queda dinero sin usar.
- Se plantaron 19 errores nuevos en el rival. Las pruebas que no usan la segunda versión los detectan todos por sí solas.
- Aparte, se compararon las dos versiones en 1.500 mercados pequeños, con cierres y saltos extremos. Coinciden en todos, y cada proporción da lo mismo sola que acompañada. En esos mercados, compartir la espera ya no cambiaría ningún resultado, porque con la regla corregida las cuentas que compran tienen las mismas monedas. De todas formas, cada una lleva la suya.

## Los datos quedan fijos

`validacion_ronda2.py` tiene escrita la huella de los ocho archivos que ChatGPT revisó (`DATOS_REVISADOS`), y no acepta ningún otro. Así, un error que quede en la descarga ya no puede llegar al resultado. Eso incluye lo que la revisión de velas no puede ver, como un archivo temporal al que le falten filas.

Como cambió el código de la descarga, Kaiser la repitió con esta versión. Revisó los 711 pares y dejó los mismos ocho archivos, byte por byte.

## Los ensayos, repetidos

Se corrieron otra vez los 1.200 mercados con el código corregido. Los tres archivos de `resultados/` tienen la huella de esta versión, `ad5671da4158`.

- **Las ocho pruebas, en 200 mercados.** Cambió un solo resultado. En el mercado 1093, el rival de la lista pasa de ganar 695 a ganar 914, y la estrategia, que gana 757, ya no aprueba la prueba 4. Ahora la aprueban 27 y no 28. Las demás cifras guardadas son iguales, y 0 de 200 aprueban las ocho.
- **La prueba 3, en los otros 1.000.** Todas las cifras son iguales. Contando también los 200 del ensayo completo, deja pasar 29 de 1.000 sin ventaja y reconoce 164 de 200 con ventaja.

## Lo que Claude revisó además

- **Las reglas, una por una.** Se compararon todas las de `docs/HIPOTESIS_RONDA2.md` con el código que las aplica. No apareció otra diferencia.
- **El registro.** Las 17 variantes de la ronda 1 se volvieron a correr en una copia de `registro.db`. Dan lo mismo y no agregan ninguna fila.
- **Una sola vez.** Si ya existe `resultados/ronda2.json`, `validacion_ronda2.py` se niega a correr.
- **Más detalle en el ensayo.** Cada mercado de `resultados/ensayo_ronda2.json` guarda ahora también la ganancia de los dos rivales.
- **Errores plantados.** Ahora son 181. Uno de los antiguos dejó de detectarse, porque la revisión final del informe lo tapaba. Se agregó una comprobación, y las pruebas los detectan todos.

## Qué revisar en la próxima auditoría

Los tres problemas, las tres observaciones y lo que cambió desde `44d2e49`: `monedas.py`, `descarga_ronda2.py`, `validacion_ronda2.py`, `ensayo_ronda2.py` y `tests_ronda2.py`. El motor de la cuenta, las reglas y el límite de 995 no cambiaron.
