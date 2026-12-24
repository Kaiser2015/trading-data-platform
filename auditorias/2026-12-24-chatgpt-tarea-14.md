# ChatGPT, auditoría de la tarea 14 (24 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b2d89854bd8819181ffec3ce0f5b101>. Revisó la versión `d4b83fc`. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: veredicto ratificado.** Las dos estrategias quedan descartadas y el examen final sigue cerrado.

ChatGPT repitió la validación completa y obtuvo lo mismo en 820 de 820 ejecuciones y en 183 de 183 campos de resultados. No encontró datos del futuro, costos omitidos ni límites cambiados después de ver un resultado.

## Las tres objeciones

Las tres son de gravedad media. Claude las reprodujo con los mismos números antes de responder.

| Hallazgo | Reproducción | Respuesta | Prueba |
| --- | --- | --- | --- |
| H14-01. La prueba 2 borraba las velas anteriores a 2023, y tendencia empezaba a operar tarde | Sharpe desde 2023: 0,99 sin esa historia y 1,33 con ella | **Corregido.** La señal conoce la historia anterior y la cuenta empieza de cero en 2023. Tendencia aprueba la prueba 2 | `test_datos_nuevos_usa_la_historia_anterior` y `test_desde_da_historia_sin_heredar_la_cuenta` |
| H14-02. La prueba 6 usaba 18 intentos y solo 17 resultados | Sharpe corregido: 0,381 con 18 y 0,397 con 17 | **Corregido.** El ejemplo del Mes 1 se contaba dos veces. Ahora son 17 y 17, y la validación se detiene si el registro tiene una variante que ella no incluye | `test_las_filas_sin_huella_no_cuentan_dos_veces`, `test_editar_el_codigo_sin_cambiar_la_senal_no_suma` y `test_validar_exige_todas_las_variantes` |
| H14-03. La prueba 5 trata como independientes las operaciones que coinciden en el tiempo | Límite inferior: +0,529 % con 53 operaciones y +0,291 % con 38 grupos | **Se acepta como debilidad y no se cambia.** El código hace lo que dice la regla aprobada, y tendencia aprueba de las dos formas. Hay una propuesta para la próxima hipótesis en `docs/RESULTADOS_ETAPA3.md` | No aplica |

## Efecto en el veredicto

Ninguno. Tendencia pasa de 4 a 5 pruebas aprobadas y sigue descartada, porque falla la 4, la 6 y la 8. La 8 basta por sí sola: la cuenta de BTC cayó 15,04 % desde su máximo y se detuvo el 27 de octubre de 2022. FVG sigue en 0 de 8.

## Correcciones a lo que Claude había escrito

- La prueba 2 no aplicaba la regla aprobada, que solo pide una cuenta nueva en cada tramo. Borrar la historia fue una decisión de Claude que no estaba escrita en ninguna parte.
- `RESULTADOS_ETAPA3.md` decía que tendencia fallaría la 2 y la 8 aunque se quitaran la 4 y la 6. Solo fallaría la 8.

Después de esto, Claude comparó las otras siete pruebas y las dos estrategias con `HIPOTESIS.md` y no encontró más diferencias.

## Limitación aceptada

Las hipótesis y los resultados entraron a GitHub en la misma versión. Las fechas de los archivos respaldan que las hipótesis se escribieron antes, pero no lo demuestran. La próxima hipótesis debe subirse a GitHub antes de correr nada.
