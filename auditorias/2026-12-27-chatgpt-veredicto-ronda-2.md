# ChatGPT, intento de tumbar el veredicto de la ronda 2 (27 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b31dbb65d208191988f709c1cf8fe51>. Revisó la versión `85a4a77`. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: el veredicto se sostiene.** Repitió las ocho pruebas desde las velas y desde los archivos de `resultados/`, y no encontró ninguna diferencia. Las reglas se aplicaron como estaban escritas y el código es el aprobado. Encontró tres imprecisiones que no cambian el resultado, y tres objeciones sobre lo que se puede concluir.

Claude repitió sus cifras y son correctas. **Tiene razón en todo.**

## Los tres hallazgos

| N.º | Hallazgo | Respuesta |
| --- | --- | --- |
| V2-01 | La segunda versión del motor (`_cuenta_simple`) tenía escrito el deslizamiento normal y no usaba el que recibe. Con costos por 1,5 daba 4.437,53, y no 4.354,06. El documento decía que las 14 cuentas coincidían | **Corregido.** Claude había visto la diferencia al verificar, y la resolvió en una copia temporal, pero no la escribió. Debió decirlo. Ahora `_cuenta_simple` usa los costos que recibe, y con ella las 14 coinciden sin adaptar nada. Dos pruebas fallan con la versión anterior |
| V2-02 | El Sharpe solo es independiente del tamaño si todos los rendimientos se multiplican por el mismo número | **Corregido** en `RESULTADOS_RONDA2.md` |
| V2-03 | La cifra de 24 % es de los mercados con agitación de 3 *o más*. Y solo ocho llegaron a la de este mercado: no alcanza para dar una probabilidad | **Corregido** en `RESULTADOS_RONDA2.md`. Los números se repiten: 12 de 50, y 2 de 8 |

## Las tres objeciones

| Objeción | Comprobación | Qué se hace |
| --- | --- | --- |
| Muchas monedas entran a la lista cuando su señal ya está encendida, y las reglas la ignoran | Se repite: 177 de 390 entradas (45 %), 172 encendidas fuera de la lista y 69 sin otra señal en esa permanencia | Está en la sección nueva «Qué no permite concluir», y en las reglas que se proponen para la ronda 3 |
| El tope de riesgo es igual, pero las dos cuentas lo usan de forma muy distinta | Las 74 operaciones de BTC y ETH son las mismas en las dos cuentas. Cambia cuánto dinero recibe cada una | En la misma sección |
| La ventaja de BTC y ETH se concentra en una época | Se repite: dos compras son el 43 % de su ganancia. Sin esos días, todavía queda arriba | Ya estaba en el documento. Ahora también en la misma sección |

También se agregaron dos matices suyos: las 30 monedas sí redujeron la volatilidad, y la ganancia de las otras monedas está mal repartida (62 ganaron y 77 perdieron).

**La ronda 2 queda cerrada.** Las 30 monedas con riesgo repartido se descartan, y el examen final sigue cerrado.
