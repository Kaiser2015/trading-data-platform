# ChatGPT, crítica de las reglas de la ronda 2 (25 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b2eff41b98481918219d089e1b4ab58>. Revisó la propuesta de la versión `2c26c63`, sin descargar ni probar nada. Este archivo resume las objeciones y da la respuesta de Claude.

**Dictamen: reglas no listas para aprobar.** Seis objeciones, cuatro de gravedad alta y dos de gravedad media. No encontró señales de que se estuvieran manipulando los resultados.

Claude comprobó cada una antes de responder, con cálculos sobre datos inventados o sobre la ronda 1, que ya se conocía. **Las seis tienen razón.** Cuatro se corrigieron como propuso ChatGPT y dos (la 2 y la 5), con una solución distinta. A la 4 se le ajustó una fórmula.

| N.º | Objeción | Gravedad | Comprobación | Respuesta |
| --- | --- | --- | --- | --- |
| 1 | Vender una moneda retirada al mínimo de su última vela usa información del futuro | Alta | Su ejemplo da 898,20 USDT por una venta imposible | **Corregido.** La posición queda inmóvil 72 horas y después vale cero. En la prueba 4, el rival la conserva a su último precio, que lo favorece. La lista mensual solo usa datos hasta el día anterior, y cada exclusión se debe a lo que el producto es desde su primer día |
| 2 | La prueba contra el azar mueve cada moneda por su lado y convierte un solo acierto en treinta | Alta | En mercados inventados sin ninguna ventaja, con correlación de 0,8, aprobaba 32 de cada 100 reglas | **Corregido de otra forma.** Se corre todo el calendario de señales junto, y así aprueba 6 de cada 100 |
| 3 | El riesgo total puede pasar de 1 % | Alta | 36 posiciones suman 1,2 %, y 45 suman 1,5 % | **Corregido.** Hay un tope que cuenta todas las posiciones abiertas, y el riesgo por operación depende del número de monedas de cada variante |
| 4 | Una tendencia de varios meses se cuenta como varios aciertos | Alta | Su ejemplo se confirma: 1,43 % con meses sueltos y cerca de 4,9 % con bloques de seis | **Corregido.** Bloques de seis meses en la prueba 5, y un control nuevo en la prueba 6 |
| 5 | Un Sharpe apenas mayor basta para conservar las 30 monedas | Media | Con «mayor y ya», una mejora de cero pasa la mitad de las veces | **Corregido de otra forma.** Tres niveles: mejora demostrada, mejora sin demostrar y no mejora |
| 6 | La prueba 4 no define qué hacer si ninguna proporción iguala la caída | Media | Es cierto: habría obligado a improvisar | **Corregido.** Proporciones de 0 a 100 % en pasos de 0,1, y se elige la que más gana sin caer más que la estrategia |

También se aceptaron sus dos precisiones sobre la prueba 8: el límite se escribe en dinero (3.000 USDT) y los meses se clasifican con las monedas elegidas el día 1.

## Dónde la respuesta no es la que propuso

- **Objeción 2.** ChatGPT propone mover juntas las señales que se solapan. Con 30 monedas casi todas se solapan en cadena, y quedarían pocos grupos, larguísimos, que no caben en otra fecha: la prueba terminaría «inconclusa». Correr todo el calendario conserva la simultaneidad y siempre se puede hacer. Para respetar la lista mensual, cada señal pasa a la moneda con el mismo puesto por volumen.
- **Objeción 4, prueba 6.** Tal como está escrita, la fórmula falla. Hay variantes con cuentas detenidas que pasan más del 90 % de los días sin moverse. En algunos sorteos su desviación es casi cero y el Sharpe se dispara a cifras sin sentido. Se divide entre la desviación original de cada variante, y queda estable.
- **Objeción 5.** ChatGPT exige que el intervalo del 95 % de la diferencia quede sobre cero para conservar las 30 monedas. Es la evidencia correcta para decir «mejora», y así quedó en el primer nivel. Pero en una simulación, una mejora real de 0,4 solo la alcanza entre 22 y 38 veces de cada 100. El segundo nivel permite seguir investigando sin darla por buena.

## Qué cambia en la ronda 1

Nada. La prueba 3 de la ronda 1 tenía el mismo defecto, porque barajaba BTC y ETH por separado. Se repitió con las dos juntas, y tendencia también supera a 1.000 de 1.000. Con bloques de seis meses, el límite inferior de la prueba 5 es de +0,165 % al mes. En el control nuevo de la prueba 6, su Sharpe de 1,19 no supera el 1,25 que daría el azar. Sigue descartada.

Estos cálculos se hicieron sobre una copia. `registro.db` no cambió, y ningún programa del proyecto tampoco.

## Qué revisar en la próxima auditoría

ChatGPT revisará estas reglas finales junto con el motor de una sola cuenta, antes de que nadie vea un resultado.
