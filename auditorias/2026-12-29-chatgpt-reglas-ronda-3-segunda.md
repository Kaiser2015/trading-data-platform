# ChatGPT, segunda auditoría de las reglas de la ronda 3 (29 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b341e80269881918b85947c401058f6>. Revisó la versión `c5e3ecf`. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobadas.** Encontró cinco problemas de gravedad media. De los trece de la primera crítica da nueve por resueltos, y los otros cuatro (R3R-07, 08, 09 y 11) los continúa en estos cinco. Buscó otra vez si algo usa el futuro, con otra prueba propia, y no encontró nada. No pide cambiar los siete datos, el modelo, el período ni el 97,5 % de los giros, ni agregar otra condición.

Claude repitió los cinco con mercados inventados, y las cifras coinciden. **Tiene razón en todos.** La tercera propuesta está en `docs/HIPOTESIS_RONDA3.md`. Ningún cálculo tocó `datos/`, y las semillas reservadas siguen sin usarse.

## Los cinco hallazgos

| N.º | Hallazgo | Comprobación | Qué cambia |
| --- | --- | --- | --- |
| R3S-01 | El control con datos de otro mercado deja ver qué moneda era | Se repite: cuando los datos 1 y 3 coinciden, la señal era de BTC o de ETH en 92,31 %, 95,83 % y 95,24 % de los casos. Cuando no, en 3 o 4 % | **Corregido.** La moneda que presta sus datos se decide por sorteo cada mes, sin mirar el puesto. En esos tres mercados, las señales con los dos datos iguales son ahora de BTC o de ETH en 10,7 %, 3,8 % y 8,0 % de los casos, parecido al 6 o 7 % de las demás. Las reglas dicen qué pasa si la moneda desaparece, o si a la otra lista le faltan monedas. El control anterior se conserva aparte. La suerte pasa 23 de 600 con el sorteo y 20 de 600 con el mismo puesto |
| R3S-02 | Una cifra indefinida podía terminar en un veredicto | Se repite: un intervalo sin extremos daba *mejora sin demostrar*, un Sharpe indefinido daba *no mejora*, y a una cuenta le podía faltar un día entero | **Corregido.** Antes de decidir se exige que existan todas las cifras, con los dos extremos del intervalo, y que las horas sean exactamente las del período. Si algo falla, también en una variante o en un sorteo, no hay veredicto. El anexo pide lo mismo en las ocho pruebas |
| R3S-03 | El anexo de las ocho pruebas todavía se podía leer de varias formas | Cierto en los tres puntos. También se repite que el programa de ensayo no hacía caso de las ventas al mínimo de la prueba 1 | **Corregido.** En la prueba 1, el sorteo es sobre todas las señales del período, antes de quitar las de nota cero. En la 7, cada variante rehace todo desde 2020. Si una prueba no se puede completar, el modelo no entra al sistema, y el resultado de la primera etapa no se toca. El programa de ensayo ahora se detiene si le piden esas ventas |
| R3S-04 | Una nota media de 50 no garantiza el mismo riesgo | Se repite: las dos cuentas piden 400 USDT, y la cartera les concede 400 y 200 | **Corregido.** Las reglas distinguen el riesgo pedido del concedido, y el ensayo guarda los dos. *Mejora demostrada* quiere decir ahora que mejoró el reparto del riesgo, y no que el modelo reconozca las buenas operaciones |
| R3S-05 | El programa no normalizaba como dicen las reglas | Se repite: en el ejemplo, la nota pasa de 75 a 50 | **Corregido.** Se divide entre la desviación poblacional, sin sumarle nada. Un dato que no varió en todo el aprendizaje vale cero ese mes. En los 1.400 mercados que usan sus propios datos no cambia ninguna decisión |

## Las afirmaciones del documento

| Decía | Ahora dice |
| --- | --- |
| Las reglas «se corrieron completas» | Se corrió completa la primera pregunta. De la segunda, solo si la cuenta gana dinero y si salta la parada. La tabla no mide cada cuánto entraría al sistema un modelo inútil |
| De las 33 mejoras sin tendencias, 19 «perdían dinero» | De las 33, 19 no cumplían el requisito de ganar dinero con los dos niveles de costos: 14 perdían con los normales y 5 solo con costos por 1,5 |
| «No depende de unos pocos meses» | «La diferencia sigue por encima de cero al sortear los meses». El ejemplo de los tres días se repite (de +0,065 a +0,382). Por eso se informa cuánta mejora queda sin los tres meses que más ayudaron |
| El error de 2019 «afecta por igual a los dos lados» | No se sabe. Las tres comparaciones que se hicieron con ese error sirvieron para escoger el diseño, y no son conclusiones comprobadas |
| «Ningún dato sirve» | Los datos no dicen para dónde va el precio. Sin tendencias podrían servir para otra cosa, porque a unas señales los costos les pesan más que a otras |
| «Algo» y «mucho», sin guardar de dónde salían las cifras | El archivo de resultados guarda los tercios según el dato inventado, y las reglas dicen cómo se promedian. Con los 200 mercados de la tabla salen 1,4 y 0,2 para «algo», y 2,0 y 0,2 para «mucho». Decía 1,5 y 0,2, y 2,0 y 0,1, porque se habían medido solo en 30 |
| La 6a exige un Sharpe «de cerca de 1,9» | Entre 1,9 y 2,1, según la forma de los rendimientos. Las cuatro cifras de ChatGPT se repiten |

## Las observaciones opcionales

ChatGPT las dejaba para el programa definitivo. Como había que repetir el ensayo, se corrigieron de una vez.

| N.º | Qué cambia |
| --- | --- |
| B30 | Las señales con la misma nota cuentan todas con la ganancia media de su grupo |
| B31 | Con menos de tres señales cerradas, los aciertos se informan como no disponibles |
| B32 | Se guardan por separado las operaciones cerradas y las que sirvieron para aprender |
| B33 | Se guardan por separado la ganancia y la parada, con cada nivel de costos |
| B34 | Las reglas dicen que la racha usa las que haya desde la quinta, también en las variantes de 16 y 24 |
| B35 | El archivo guarda las cifras completas, sin redondear |
| B36 | Las reglas dicen que el dato 6 del mercado que presta es su `z`, y no su volumen |

## Dos aclaraciones

- **El control del mismo puesto cambia en un detalle.** Antes, si una moneda desaparecía, todas las que iban detrás subían un puesto, y la señal del puesto 30 recibía los datos del 1. Ahora solo cambia la que falta.
- **Se usan otra vez las semillas 80.000 a 80.599.** Con ellas no se escogió nada, y ninguna regla cambió. Repetirlas permite comprobar que las correcciones no mueven lo que no debían mover. En los 1.400 mercados que usan sus propios datos salen las mismas decisiones. Las cifras se compararon con los cinco decimales que guardaba el archivo anterior: cambian los tercios de los mercados con notas empatadas, por B30, y el último decimal de un Sharpe, en el mercado 80157. *(Corregido tras la tercera auditoría. Decía que solo cambiaban los tercios.)*

## El ensayo, otra vez

| Mejoras demostradas | Segunda propuesta | Tercera |
| --- | --- | --- |
| No hay tendencias | 33 de 600 (5,5 %) | 33 de 600 (5,5 %) |
| Datos de otro mercado, con la moneda por sorteo | | 23 de 600 (3,8 %) |
| Datos de otro mercado, con la moneda del mismo puesto | 18 de 600 (3,0 %) | 20 de 600 (3,3 %) |
| Por épocas | 9 de 200 (4,5 %) | 9 de 200 (4,5 %) |
| La relación se invierte en 2023 | 12 de 200 (6,0 %) | 12 de 200 (6,0 %) |
| Un dato distingue algo | 42 de 200 (21,0 %) | 42 de 200 (21,0 %) |
| Un dato distingue mucho | 90 de 200 (45,0 %) | 90 de 200 (45,0 %) |

## Cómo se comprobó

- `tests_ronda3.py` pasa de 15 a 22 pruebas. Cada corrección del programa tiene la suya, con el ejemplo de ChatGPT, y falla sin ella.
- Se plantaron 66 errores en el programa, de a uno, 29 de ellos sobre estas correcciones. Las pruebas detectan 65. El otro es dividir entre `n − 1` y no entre `n` al normalizar, y no cambia ninguna nota. Al principio se escaparon otros cuatro, y por eso tres pruebas son ahora más exigentes.
- Nueve mercados se rehicieron enteros con otro código, siguiendo solo las reglas escritas: el sorteo de monedas, las notas, las cuentas, el intervalo, los giros y las variantes. Coinciden todas las cifras.
- Los intervalos, los Sharpe, los tercios y las decisiones de los 2.600 mercados se recalcularon aparte, desde los rendimientos de cada día y las notas. También coinciden.
- Las pruebas pasan con las dos versiones de pandas, y sin numba.
