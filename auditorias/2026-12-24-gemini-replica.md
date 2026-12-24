# Gemini, réplica independiente del motor (24 de diciembre de 2026)

Recibió `para_gemini/descripcion.md` y `para_gemini/velas_2020.csv`. No recibió código ni resultados.

| Comparación | BTC | ETH |
| --- | --- | --- |
| Ejecuciones | 654 de 654 | 676 de 676 |
| Fecha, lado y motivo | Todos iguales | Todos iguales |
| Mayor diferencia en cantidad, precio o comisión | 0,00000000000006 % | 0,00000000000002 % |
| Capital final | 8.943,59 | 10.201,58 |

**Actualización del mismo día:** la descripción cambió después de la primera réplica (margen de redondeo y stop sobre la apertura), y Gemini reescribió su código. Kaiser lo ejecutó en su computador y Claude lo repitió aparte.

| Comparación de la réplica actualizada | Resultado |
| --- | --- |
| Ejecuciones de enero a junio de 2020 | 1.330 de 1.330 iguales |
| Casos límite (`para_gemini/casos_limite.csv`) | 10 de 10 iguales en vela, motivo, cantidad, precio, comisión y capital final |

Diferencia conocida: para precios menores que 1, el margen de redondeo de Gemini es un poco más ancho que el del motor. No afecta a BTC ni a ETH.

**Qué prueba:** el motor hace lo que dice la descripción, con datos reales de enero a junio de 2020.

**Qué no prueba:** que las reglas de la descripción sean buenas. Los errores de redondeo que encontró ChatGPT estaban en las reglas mismas, así que Gemini no podía verlos.

La comparación se repitió después de corregir el motor y sigue coincidiendo por completo.
