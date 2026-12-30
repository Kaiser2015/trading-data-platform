# ChatGPT, tercera auditoría de las reglas de la ronda 3 (29 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b346c9e8bac8191a100d53d5cef787c>. Revisó la versión `875626f`. Este archivo resume el resultado y da la respuesta de Claude.

**Dictamen: aprobadas.** Los cinco hallazgos de la segunda auditoría quedan cerrados, y no hay ninguno abierto de gravedad alta o media. Recalculó las 2.600 decisiones del ensayo, repitió varios mercados desde las velas y cambió el futuro de un mercado que presta datos: todo coincide, y nada anterior se movió. Dejó siete observaciones de gravedad baja, y dice que no hace falta otra auditoría por ellas.

Claude repitió las siete, y las cifras coinciden. **Son precisiones: ninguna cambia una regla para decidir, un número escogido ni un resultado.** Se incluyeron antes de que Kaiser apruebe, para que las reglas aprobadas ya las tengan.

## Las siete observaciones

| N.º | Observación | Comprobación | Qué cambia |
| --- | --- | --- | --- |
| B37 | Dos señales de la misma moneda en un mismo mes reciben los datos de la misma moneda prestada | Se repite: en cuatro mercados hay seis parejas con datos de BTC las dos veces, y las seis son de una misma moneda | Las reglas ya no dicen que los datos prestados no tengan ninguna relación con la señal. Dicen qué se conserva, y por qué el modelo no lo aprovecha |
| B38 | El Sharpe de 1,9 a 2,1 que pide la prueba 6a no vale para cualquier forma de los rendimientos | Se repite: con una forma extrema, 1,85 aprueba, y con la contraria, 2,15 falla | Las reglas lo presentan como una orientación. Decide que la cifra corregida llegue a 0,95 |
| B39 | Un remuestreo de 47 meses no siempre tiene 1.430 días | Se repite: van de 1.417 a 1.441, y solo 1.101 de 10.000 tienen 1.430 | Los días exactos se exigen a la serie original. A cada remuestreo se le exigen 47 meses completos |
| B40 | Llamadas por separado, las dos funciones que deciden aceptaban cifras imposibles | Se repite con un número de variantes indefinido y con una ganancia infinita | Las dos se detienen |
| B41 | Una lista incompleta del mercado que presta solo se notaba si ese mes había señales | Se repite en los tres ejemplos | Se revisan todas las listas desde enero de 2020 antes de repartir. Las de los 600 mercados del ensayo están completas |
| B42 | Faltaba decir que los empates solo se promedian en los tercios | Se repite: 40 % de los giros con las ganancias de cada señal, y 100 % si se promediaran | Está en las reglas y en el programa. La cuenta no cambia |
| B43 | La respuesta anterior decía que en 1.400 mercados no cambiaba ninguna cifra, salvo los tercios | Cierto: en el mercado 80157 una nota pasa de 48,46 a 48,58, y el capital final cambia 0,02 USDT | Se corrigió la respuesta. A los cinco decimales que se compararon es la única diferencia, y la decisión es la misma |

También se aclaró que el 67 % y el 60 % de la concentración comparan promedios, y qué señal va primero cuando dos se encienden a la vez.

## Qué permite esta aprobación

Es la aprobación de las reglas. **No autoriza correr con datos reales ni abrir el examen final.** Antes de eso faltan:

1. La aprobación de Kaiser. *Hecha el 29 de diciembre de 2026.*
2. El programa definitivo, con las correcciones B25 a B29.
3. Que dé lo mismo que el ensayo, y que pase el control de los 800 mercados reservados.
4. Otra auditoría de ChatGPT, esta vez del programa.

ChatGPT ya avisó qué va a mirar en las ocho pruebas: que cada nota siga con su señal al reordenar el calendario de la prueba 3, y que en la 6b todas las variantes reciban los mismos meses sorteados.

## Cómo se comprobó

- El programa de ensayo, con las revisiones nuevas, da las mismas filas cifra por cifra en 49 mercados: siete de cada escenario. El archivo de resultados no cambia.
- Las listas de los 600 mercados que prestan datos tienen 30 monedas distintas en los 71 meses. La revisión nueva no habría detenido ninguno.
- `tests_ronda3.py` sigue con 22 pruebas, y tres son más exigentes. Se plantaron nueve errores más, y las pruebas detectan los nueve.
- Las pruebas pasan con las dos versiones de pandas, y sin numba.
