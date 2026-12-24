# Gemini, réplica independiente del motor (24 de diciembre de 2026)

Recibió `para_gemini/descripcion.md` y `para_gemini/velas_2020.csv`. No recibió código ni resultados.

| Comparación | BTC | ETH |
| --- | --- | --- |
| Ejecuciones | 654 de 654 | 676 de 676 |
| Fecha, lado y motivo | Todos iguales | Todos iguales |
| Mayor diferencia en cantidad, precio o comisión | 0,00000000000006 % | 0,00000000000002 % |
| Capital final | 8.943,59 | 10.201,58 |

**Pendiente:** la descripción cambió después de esta réplica (margen de redondeo y stop sobre la apertura). Falta que Gemini la actualice y pase los casos límite.

**Qué prueba:** el motor hace lo que dice la descripción, con datos reales de enero a junio de 2020.

**Qué no prueba:** que las reglas de la descripción sean buenas. Los errores de redondeo que encontró ChatGPT estaban en las reglas mismas, así que Gemini no podía verlos.

La comparación se repitió después de corregir el motor y sigue coincidiendo por completo.
