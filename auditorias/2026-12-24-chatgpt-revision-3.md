# ChatGPT, tercera auditoría de la tarea 11 (24 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b2d5a0b87388191a80b373b7fd85ffb>. Este archivo resume los hallazgos y da la respuesta de Claude.

Dictamen de ChatGPT: no aprobada, con tres condiciones de cierre y dos hallazgos de gravedad baja. Confirmó como resueltos los hallazgos N01, N02 (en su ejemplo), N03 y N04 del segundo informe.

## Condiciones de cierre

| Condición | Gravedad | Respuesta | Prueba |
| --- | --- | --- | --- |
| Dos reglas distintas deben contar 1, 2, 2, 2, estén en el mismo archivo o en archivos separados | Alta | Cumplida. La huella de la señal incluye ahora el nombre de la función y siempre `analytics.py` | `test_conteo_de_dos_reglas_en_uno_o_dos_archivos` y `test_cambiar_los_indicadores_cambia_la_version_de_la_senal` |
| Una vela sin activo debe rechazarse antes de simular | Media | Cumplida. El motor rechaza también velas sin fecha, faltantes, con `n_trades` vacío o con un mínimo mayor que la apertura o el cierre | `test_rechaza_datos_que_harian_perder_una_salida` |
| La réplica de Gemini debe aplicar las reglas vigentes | Media | Cumplida. Gemini reescribió su réplica con las reglas vigentes: coincide en las 1.330 ejecuciones y en 10 de 10 casos límite. Los dos ejemplos de la auditoría son los casos 01 y 03 | `para_gemini/casos_limite_gemini.csv` |

## Gravedad baja

| Hallazgo | Respuesta | Prueba |
| --- | --- | --- |
| B01: un riesgo de 2 y otro de 2.0 contaban como dos variantes | Corregido | `test_numeros_iguales_no_son_variantes_distintas` |
| B02: la semilla cambiaba la exposición sin cambiar ninguna operación | Corregido | `test_tiempo_comprado_cuenta_las_velas_con_stop` |

## Correcciones a respuestas anteriores de Claude

- `2026-12-24-respuesta-revision-2.md` se escribió con el resumen del segundo informe, que omitía tres incidencias: datos incompletos, réplica de Gemini y B01. Las tres están respondidas aquí.
- Claude escribió que las correcciones de la primera auditoría no cambiaron ningún resultado. El capital y las operaciones no cambiaron, pero el tiempo comprado sí: de 2,98 % a 3,02 % en BTC y de 3,11 % a 3,15 % en ETH.

## Limitación aceptada por los dos

Las mezclas al azar eligen entre el stop y el mínimo de la vela, no precios intermedios. ChatGPT mostró un caso donde un precio intermedio da un resultado peor que los dos extremos. La prueba de la etapa 3 mide resistencia y no garantiza un límite.
