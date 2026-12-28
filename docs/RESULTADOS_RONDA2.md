# Resultados de la ronda 2

**Veredicto: repartir el riesgo entre 30 monedas no mejora la estrategia. Esa versión se descarta.** Aprobó 6 de las 8 pruebas, y la misma regla con solo BTC y ETH dio un resultado mejor. El examen final sigue cerrado. Falta que ChatGPT intente tumbar este veredicto.

Reglas y límites: `HIPOTESIS_RONDA2.md`, aprobado y subido a GitHub antes de correr. Se corrió una sola vez, el 27 de diciembre de 2026 a las 21:40, con la versión `b03beb3`, la que aprobó ChatGPT en su sexta auditoría. Datos de enero de 2020 a noviembre de 2025, en una cuenta simulada de 20.000 USDT y con costos incluidos.

## La comparación que decide

| Cifra | 30 monedas | Solo BTC y ETH |
| --- | --- | --- |
| **Sharpe anual** | **0,91** | **1,38** |
| Ganancia | +4.577 USDT (+22,9 %) | +18.959 USDT (+94,8 %) |
| Caída máxima | 6,2 % | 10,6 % |
| Operaciones cerradas | 1.041 | 74 |
| Ganado por cada USDT perdido | 2,03 | 4,51 |
| Ganancia media de una operación, en veces lo que arriesgaba | 0,61 | 1,98 |

La diferencia de Sharpe es de −0,47. Su intervalo del 95 % va de −0,92 a −0,08: queda completo por debajo de cero. No es solo que falte demostrar una mejora. En estos datos, repartir entre 30 monedas empeoró el resultado.

Las reglas decían qué hacer: si el Sharpe no es mayor que el de BTC y ETH, el resultado es *no mejora*, y se descarta por escrito.

Las ganancias en USDT no se comparan directamente, porque la cuenta de BTC y ETH mantuvo más riesgo abierto: 0,40 % del capital en promedio, contra 0,28 %. El Sharpe no depende de ese tamaño, y por eso es el que decide.

## Las ocho pruebas, con 30 monedas

| N.º | Prueba | Resultado |
| --- | --- | --- |
| 1 | Costos | **Aprueba.** +4.354 con costos por 1,5; +3.949 con todos los stops al mínimo; ganan 1.000 de 1.000 mezclas |
| 2 | Datos nuevos | **Aprueba.** Sharpe de 0,91 hasta 2022 y de 0,91 desde 2023 |
| 3 | Contra el azar | **Aprueba.** Supera a 1.000 de 1.000 calendarios, pero vale menos de lo que parece (ver las advertencias) |
| 4 | Contra comprar y mantener | Falla. Ganó 4.577 con una caída de 6,2 %. Tener siempre un 5,1 % en BTC y ETH habría ganado 5.078 sin caer más. Al otro rival, las 30 monedas por partes iguales, sí le gana: 2.012 |
| 5 | Intervalo de confianza | **Aprueba.** Gana 0,297 % al mes en promedio, con un límite inferior de +0,084 % |
| 6 | Corrección por intentos | Falla las dos partes. a) 0,571, y se exigía 0,95. b) Su Sharpe de 0,91 no llega al 1,25 que daría la suerte entre 27 intentos |
| 7 | Sensibilidad | **Aprueba.** Ganan 8 de 8. La peor, con entrada de 576 velas, +3.766 |
| 8 | Tipo de mercado | **Aprueba.** +7.773 en los meses de subida, −2.790 en los de caída y −405 en los laterales. La parada no saltó |

| Año | Ganancia con 30 monedas | Sharpe con 30 | Sharpe con BTC y ETH |
| --- | --- | --- | --- |
| 2020 | +1.542 | 1,66 | 3,22 |
| 2021 | +1.387 | 1,33 | 1,17 |
| 2022 | −700 | −1,62 | −0,95 |
| 2023 | +1.774 | 1,58 | 1,54 |
| 2024 | +545 | 0,61 | 1,56 |
| 2025, hasta noviembre | +30 | 0,07 | 0,67 |

## Qué se aprende

Son descripciones hechas después de ver el resultado. No cambian el veredicto ni aprueban nada.

- **Las otras monedas ganan, pero rinden bastante menos por el mismo riesgo.** Dentro de la cuenta de 30, una operación en BTC o ETH ganó en promedio 1,98 veces lo que arriesgaba, y una en las demás, 0,50. De 1.041 operaciones, 967 fueron en las demás. Al repartir, casi todo el riesgo se fue a donde la regla rinde menos.
- **Tener más monedas no protegió del mal año.** En 2022 perdieron las dos cuentas, y el Sharpe de la de 30 fue peor.
- **La de 30 depende menos de pocos aciertos.** Sus diez mejores operaciones suman el 46 % de la ganancia. En la de BTC y ETH suman el 89 %, y solo dos compras de octubre de 2020 son el 43 %. Aun quitando los días que duraron esas dos compras, BTC y ETH quedan arriba: Sharpe de 1,12 contra 0,76.

## Advertencias

- **La cuenta de BTC y ETH no queda aprobada.** Es la vara para medir, no una candidata. Usa la misma regla que se descartó en la ronda 1, y aquí no se le aplicaron las ocho pruebas. Escogerla ahora porque salió mejor sería escoger después de ver el resultado. Además, su ventaja depende de pocas operaciones.
- **La prueba 3 vale menos de lo que parece.** La agitación fue de 5,2. De 1.000 mercados inventados sin ventaja, solo 8 llegaron a tanto, y cuando pasa de 3 la suerte aprueba esta prueba más veces: 24 de cada 100. Eso estaba escrito antes de correr, en `DETALLES_RONDA2.md`.
- **No es una prueba independiente.** BTC y ETH ya se habían visto en este mismo período. El intervalo dice qué pasó en estos seis años, no qué pasará.

## Qué sigue

1. ChatGPT intenta tumbar el veredicto.
2. Claude propone las reglas de la ronda 3, donde entra el aprendizaje automático. Ahí se decide con qué monedas se entrena el modelo. Kaiser las aprueba antes de probar nada.

## Cómo se verificó

Ninguna de estas repeticiones es una variante nueva ni tocó `registro.db`.

- **Las estadísticas,** desde los archivos guardados y con fórmulas escritas aparte: Sharpe, ganancias, meses, años y Sharpe corregido dan lo mismo. Los remuestreos, con otro sorteo, dan casi lo mismo: 0,083 contra 0,084 en la prueba 5; 1,27 contra 1,25 en la 6b, y de −0,93 a −0,08 en la diferencia de Sharpe.
- **Las cuentas,** desde las velas. Se rehicieron las señales y el ATR con otro código, y se pasaron por la segunda versión del motor (`_cuenta_simple`). Las 14 cuentas de la corrida tienen el mismo capital final, las mismas operaciones y la misma caída.
- **Los rivales de la prueba 4,** con su versión aparte (`_rival_simple`): ganan lo mismo, y con 0,1 puntos más habrían caído más que la estrategia.
- **La prueba 3:** los 1.000 calendarios se repitieron y dieron lo mismo. Diez de ellos se rehicieron también con la segunda versión del motor.
- **La prueba 8:** los tipos de mes y sus ganancias, calculados aparte, coinciden.

## Dónde está todo

`registro.db` tiene los 14 experimentos de esta ronda (números 30 a 43) y el resultado completo. En `resultados/` están `ronda2.txt` (lo que se vio en la pantalla), `ronda2.json` (todas las cifras), `ronda2_curva.csv` (el capital de las dos cuentas, día por día) y `ronda2_diarios.csv` (los rendimientos de las 27 variantes). `correr_ronda2.py` ya no vuelve a calcular: el mismo comando solo escribe otra vez esos archivos.
