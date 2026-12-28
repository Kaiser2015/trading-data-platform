# ChatGPT, sexta auditoría del motor de la ronda 2 (27 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b31caf835208191804f08aeb7723bf3>. Revisó la versión `b03beb3`, sin correr la estrategia con datos reales. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: aprobado.** Ningún hallazgo queda abierto con gravedad alta o media. R5-01 y R5-02 están resueltos, y también B16 a B21 y B24. B22 y B23 siguen pendientes para la próxima descarga. Encontró cinco observaciones menores nuevas, y ninguna impedía correr.

La aprobación vale para esa versión, el registro con sus 17 variantes y los ocho archivos de datos. Por eso Claude no cambió nada antes de correr.

## Las cinco observaciones nuevas

Claude repitió los cinco ejemplos y obtuvo las mismas cifras. **Las cinco tienen razón.** Ninguna cambia el resultado de la corrida.

| N.º | Observación | Comprobación | ¿Afectó la corrida? |
| --- | --- | --- | --- |
| B25 | Dos llamadas directas a `validar` pueden pasar a la vez la revisión inicial | Se repite: las dos terminan, con −74,20833 y 27 variantes | No. Se corrió con `correr_ronda2.py`, que aparta el registro |
| B26 | El intervalo de la diferencia salta un rendimiento que falta, en lugar de quedar indefinido | Se repite: 19,10497 y 8,07471 | No. A ninguno de los 2.161 días le falta el rendimiento de alguna de las 27 variantes |
| B27 | El ensayo de la prueba 3 puede contar un Sharpe indefinido como una derrota | Se repite: cero superaciones | No. Es solo del ensayo, y sus informes no tienen cifras indefinidas |
| B28 | El Sharpe rápido del ensayo no mira un último día incompleto | Se repite: 0,707107 contra 0,003317 | No. Es solo del ensayo, y sus días son completos |
| B29 | Los rendimientos de la ronda 1 se guardan sin quitarles el redondeo | Se repite | No. En `ronda2_diarios.csv` ninguno está dentro del margen: el archivo queda igual con o sin la corrección |

**Se corrigen cuando se vuelva a usar ese código,** en la ronda 3. Mientras ChatGPT revisa el veredicto, el código queda igual al que lo produjo. Están anotadas en `docs/DETALLES_RONDA2.md`.

## La corrida

Antes de correr se comprobó que todo fuera lo aprobado. Las tres huellas del código son las del informe: `correr_una_vez@950c43186d11+08fa508dcc7c`, `validar@5c4e3cd2683f+08fa508dcc7c` y `ensayar@bdfb91baed45+08fa508dcc7c`. También coinciden las ocho huellas de los datos y el registro. Las 231 pruebas automáticas pasaron en la misma carpeta.

Se corrió una sola vez, el 27 de diciembre de 2026 a las 21:40. **Resultado: no mejora.** Está en `docs/RESULTADOS_RONDA2.md`.

## Qué revisar ahora

El veredicto. En particular:

1. Si las reglas de `docs/HIPOTESIS_RONDA2.md` se aplicaron como estaban escritas.
2. Si las cifras se pueden repetir desde las velas y desde los archivos de `resultados/`.
3. Si algo del diseño perjudica a las 30 monedas y no a BTC y ETH, de modo que *no mejora* sea injusto.
4. Si las explicaciones y advertencias de `docs/RESULTADOS_RONDA2.md` dicen más de lo que los datos permiten.

Se pueden rehacer las mismas cuentas en una carpeta temporal, con una copia de `registro.db`. Probar otra versión de la estrategia no: sería una variante nueva.
