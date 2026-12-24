# Respuesta a la segunda revisión de ChatGPT (24 de diciembre de 2026)

Dictamen de ChatGPT: los 8 errores de la primera auditoría quedaron resueltos, pero la tarea 11 sigue sin aprobar por 5 hallazgos nuevos.

Esta respuesta se escribió con el resumen de ChatGPT. El informe completo, `2026-12-24-chatgpt-revision-tarea-11.md`, todavía no estaba en esta carpeta. Los ejemplos los construyó Claude.

| N.º | Hallazgo | Gravedad | Reproducción | Corrección | Prueba |
| --- | --- | --- | --- | --- | --- |
| R2-1 | Vender siempre al mínimo no garantiza el peor resultado | Alta | ETH: siempre al mínimo termina en 9.866,32; una mezcla, en 9.834,69 | `Costos.prob_stop_al_minimo` y `semilla` permiten probar mezclas al azar. Ya no se llama "peor caso" | `test_siempre_al_minimo_no_es_el_peor_caso` y `test_mezcla_al_azar_de_stops` |
| R2-2 | Dos estrategias distintas pueden contar como una variante | Alta | Mismo nombre, dos funciones, dos períodos: contaba 1 | Cada variante lleva la huella del código de su señal. Se rechazan funciones anónimas | `test_registro_cuenta_estrategias_distintas_en_datos_distintos`, `test_version_de_senal_sigue_los_archivos_importados` y `test_registro_rechaza_funciones_anonimas` |
| R2-3 | El registro puede confundir operaciones distintas | Media | Mínimos que difieren en el decimal 9: el stop cambia de hora y quedaba un solo experimento | La huella usa los números exactos, y al repetir se comparan todas las métricas | `test_registro_distingue_diferencias_minimas` |
| R2-4 | Tiempo de exposición inconsistente | Baja | Salir en la apertura contaba la vela si era por stop y no la contaba si era por señal | No se cuenta en ninguno de los dos casos | `test_tiempo_comprado_cuenta_las_velas_con_stop` |
| R2-5 | Una caída máxima diminuta detiene el motor sin pérdidas | Baja | Con 0,0000000001 se detenía en la primera vela | El mínimo permitido es 0,1 % | `test_limite_de_caida_diminuto_se_rechaza` |

## Qué limitaciones se aceptan

- **Stops dentro de la vela.** Con velas de 1 hora no se puede saber el precio exacto de venta, y ninguna simulación garantiza el peor caso. La etapa 3 exige ganar con todos los stops al mínimo y en el 95 % de 1.000 mezclas al azar.
- **El conteo de variantes** no detecta una función que lea el azar, la fecha o un archivo externo, si además se prueba siempre con velas distintas. Las estrategias de la etapa 3 no pueden hacer nada de eso.

## Efecto en los resultados ya obtenidos

Ninguno. La primera corrida da el mismo capital y las mismas operaciones, y la réplica de Gemini sigue coincidiendo en las 1.330 ejecuciones.
