# ChatGPT, auditoría del código (24 de diciembre de 2026)

Dictamen de ChatGPT: tarea 11 no aprobada, con 8 hallazgos confirmados y 2 sospechas. Claude reprodujo los 8 con los mismos números y los corrigió.

| N.º | Hallazgo | Gravedad | Respuesta | Prueba en `tests_motor.py` |
| --- | --- | --- | --- | --- |
| H01 | El motor mira si la vela actual tuvo operaciones | Sospecha | Se mantiene, explicado abajo | `test_no_opera_en_horas_sin_mercado` |
| H02 | Acepta velas duplicadas | Media | Corregido: las rechaza | `test_rechaza_velas_duplicadas` |
| H03 | "Comprar y mantener" compra sin mercado | Media | Corregido: espera a la primera vela con operaciones | `test_comprar_y_mantener_espera_a_que_haya_mercado` |
| H04 | Un stop puede ignorarse por redondeo | Alta | Corregido: margen de una parte en mil millones | `test_stop_con_decimales_no_se_escapa` |
| H05 | Se puede perder más de lo planeado con un ATR diminuto | Alta | Corregido: no compra si el stop no queda bajo el mercado | `test_no_compra_si_el_stop_queda_sobre_el_mercado` y `test_sin_saltos_nunca_se_pierde_mas_de_lo_planeado` |
| H06 | La parada por caída puede activarse tarde por redondeo | Alta | Corregido: mismo margen | `test_parada_con_decimales_no_se_escapa` |
| H07 | Vender justo en el stop puede ser optimista | Sospecha | Se acepta la limitación y se mide con escenarios adversos | `test_stop_al_minimo_a_mano` |
| H08 | El tiempo comprado no cuenta velas con stop | Baja | Corregido | `test_tiempo_comprado_cuenta_las_velas_con_stop` |
| H09 | El registro confunde experimentos distintos | Alta | Corregido: la huella incluye todo lo que usa el motor | `test_registro_distingue_todo_lo_que_cambia_el_resultado` |
| H10 | No cuenta como variante cambiar el riesgo | Media | Corregido | La misma de H09 |

## Efecto en los resultados ya obtenidos

Ninguno. Al repetir la corrida con el motor corregido, el capital final y las ejecuciones son iguales.

- H05 nunca ocurre en los datos de diseño: en ninguna vela el stop queda sobre el mercado.
- H04 y H06 no aparecieron en esta corrida, pero podían aparecer en cualquier otra.

## H01: por qué no es información del futuro

El motor solo pregunta si hubo mercado en esa hora, no cuánto se operó. En los datos de diseño eso ocurre en 34 velas por activo: 31 horas en que faltan datos y 3 con volumen cero. Una orden real tampoco se habría llenado en esas horas. En la etapa 4, el bot lo sabrá porque la orden no se ejecuta.

## H07: cuánto importa

En las 572 salidas por stop de la señal de ejemplo, sin la parada por caída, el mínimo de la vela quedó 0,31 % por debajo del stop en el caso típico y 15,53 % en el peor.

| Capital final contra el inicial | BTC | ETH |
| --- | --- | --- |
| Venta en el stop | −10,56 % | +2,02 % |
| Venta al mínimo de la vela | −12,26 % | −1,34 % |

**Corrección:** aquí decía que el resultado real está entre los dos y que el mínimo de la vela es el peor caso. Es falso. Una mezcla de ventas en el stop y al mínimo puede terminar peor que cualquiera de los dos extremos. Ver `2026-12-24-respuesta-revision-2.md`.
