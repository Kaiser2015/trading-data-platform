# Tarea 11 · Segunda auditoría del motor

**24 de diciembre de 2026 · Revisión 646dd2f · Motor de la etapa 2**

Los ocho errores confirmados en la primera auditoría dejaron de reproducirse con sus datos originales. La simulación base repite las 1.330 ejecuciones de la réplica independiente. Persisten dos problemas que afectan la evaluación de estrategias. **Vender siempre al mínimo puede dar un capital final mayor que otra combinación de ejecuciones** y **dos reglas de señal diferentes pueden contarse como una sola variante**. En el apartado 4 también demuestro que el registro todavía puede perder una salida de emergencia.

## Alcance y evidencia

Leí las instrucciones de auditoría, el plan, las decisiones, la bitácora, la arquitectura, los tres informes anteriores y el código que aplica las correcciones. Comparé los resultados con la respuesta de Claude en `2026-12-24-chatgpt-codigo.md` y con la réplica independiente de `2026-12-24-gemini-replica.md`. Las referencias de línea corresponden a la versión revisada. El archivo local `para_gemini/replica_gemini.py` se comprobó por separado.

Ejecuté Python 3.12.3, NumPy 2.3.4, pandas 2.3.3 y PyArrow 24.0.0 en una copia temporal fuera del repositorio. Usé bases de datos de prueba separadas. No abrí el examen, los archivos mensuales reservados ni archivos de credenciales. El código y el registro del proyecto permanecieron intactos.

| Pruebas originales | Superadas |
| --- | ---: |
| `tests.py` | 28 de 28 |
| `tests_descarga.py` | 15 de 15 |
| `tests_motor.py` | 38 de 38 |
| **Total** | **81 de 81** |

La prueba de rechazo de las fechas del examen, bloqueada en la primera auditoría, pasó con el archivo artificial que genera la propia prueba.

### Resultado de los diez casos anteriores

| Caso y gravedad anterior | Estado tras repetirlo | Resultado observado |
| --- | --- | --- |
| H01 · Media, sospecha | Explicación aceptada para la simulación | Con 0, 1 y 500 transacciones, saldos de 1.000, 1.025 y 1.025. El filtro solo diferencia ausencia y presencia de mercado. |
| H02 · Media | Resuelto | Dos velas BTC a las 00:00 provocan `ValueError` antes de operar. BTC y ETH a la misma hora sí se admiten. |
| H03 · Media | Resuelto | Precios 100, 120 y 120. Sin actividad en la primera vela, la referencia compra a 120 y gana 0 %. Sin mercado durante todo el período también devuelve 0 %. |
| H04 · Alta | Resuelto | Entrada 100,05 y ATR 0,06. Con mínimo 99,93 o 99,92 vende en esa misma vela y conserva 996,306592 de 1.000. Con 99,94 permanece comprado y la siguiente apertura a 90 deja 897,304045. |
| H05 · Alta | Resuelto | Con 1.000, riesgo 0,10 %, apertura 100 y ATR 0,01 el motor descarta la compra. Con ATR 0,025 también la descarta por igualdad. Con 0,026 sí entra. |
| H06 · Alta | Resuelto para el límite probado | De 100 a 85,00000000000001 con límite 15 %. La parada queda marcada en la segunda vela. Hubo una compra y una venta, sin reentrada. Véase N03 para un límite extremo. |
| H07 · Alta, sospecha | Limitación medida. Conclusión sobre el peor caso refutada | Con 2,5 unidades, entrada 100, salida prevista 96 y mínimo 90, el modo normal deja 990 y el nuevo modo 975. Ambos se calcularon sin costos para aislar el efecto. Véase N01. |
| H08 · Baja | Parcial | Una compra y una salida en la segunda de dos velas ahora dan 50 %. Con una tercera vela fuera dan 33,33 %. Hay una inconsistencia en las ventas de apertura, N02. |
| H09 · Alta | Parcial | Los cinco casos anteriores producen cinco identificadores distintos y repetir el primero conserva su identificador. Otra combinación todavía pierde información, N04. |
| H10 · Media | Resuelto el cambio de riesgo. Conteo general parcial | El 1 % y el 2 % dan 1.025 y 1.050, respectivamente, y se cuentan por separado. Véanse N05 y N06. |

Los casos sin costos son controles aritméticos. Las cifras de rendimiento sobre datos de diseño incluyen la comisión del 0,10 % y el deslizamiento del 0,05 % por ejecución. Todas las cuentas se expresan en USDT.

## 1. Uso de datos del futuro

**Sin anticipación demostrada** en los indicadores, la normalización del volumen, la unión de velas, las señales ni el tamaño de la compra. Para probar `agregar_indicadores` y `contexto_multi_timeframe` de `analytics.py`, alteré precios y volúmenes futuros de una serie artificial de 800 filas de BTC y ETH. Usé velas de una y cuatro horas. Las 620 filas y 95 ejecuciones previas al corte quedaron idénticas. Los resultados posteriores sí cambiaron.

En `estrategia.py`, `_simular_activo` (154 y 172–196), la señal y el ATR proceden de la vela anterior. Interpreto la apertura como la primera transacción disponible y `n_trades > 0` como condición para ejecutar. No encontré decisiones basadas en el número final de transacciones una vez que es positivo. H01 queda cerrado bajo ese supuesto. Por activo comprobé 31 horas ausentes que se completaron y 3 velas originales sin transacciones. Un hueco del archivo, por sí solo, no prueba que el mercado estuviera cerrado.

## 2. Costos y precios de ejecución

**Sin costos omitidos en los escenarios revisados.** Recalculé precios y comisiones de las 1.330 ejecuciones base y de las 864 del escenario al mínimo mediante las aperturas, los mínimos y el ATR previo. Las diferencias de precio fueron cero y las de comisión inferiores a 0,000000000000002 USDT. En el control con precio de mercado constante de 100, la compra fue a 100,05 y la venta a 99,95. Las comisiones fueron 0,235740 y 0,235505. El saldo pasó de 1.000 a 999,293133.

### N01 · Alta · Confirmado · Vender al mínimo no establece un límite inferior para el saldo final

**Ubicación.** `costos.py`, `Costos` (22–25), y `estrategia.py`, `_simular_activo` (193–202) y `backtest_realista` (271–276). Afecta la conclusión de H07 en la respuesta de Claude y la interpretación de la prueba de la etapa 3.

El mínimo da el peor precio de esa venta dentro de los supuestos modelados. Una venta peor puede activar antes la parada definitiva y evitar pérdidas posteriores. Por ello, los dos escenarios fijos no delimitan todos los saldos finales posibles.

**Ejemplo reproducible con costos.** Capital 100, ATR suministrado de 0,30 para aislar el motor, riesgo por operación del 1 %, multiplicador 2 y parada del 15 %. Todas las velas tienen actividad. Los pares apertura/mínimo son (100/100), (100/100), (120/120), (100/84), (100/100), (100/100) y (96/96). Cada cierre y máximo coincide con su apertura. Las señales son 1, 0, 1, 0, 1, 1 y 0.

La primera operación lleva la cuenta a 119,640539. El umbral de parada es 101,694458. En la siguiente operación la referencia de salida es 99,45. La misma vela podría pasar por 86 antes de tocar 84. Comparé los siguientes precios de ejecución antes de aplicar deslizamiento.

| Venta de emergencia | Capital tras la venta | Consecuencia | Capital final |
| --- | ---: | --- | ---: |
| A 99,45 | 118,626104 | Vuelve a comprar a 100 y sale al abrir a 96 | 113,539928 |
| Al mínimo de 84 | 100,197011 | Se detiene antes de la última compra | 100,197011 |
| A 86, entre ambos precios | 102,582654 | Vuelve a comprar a 100 y sale al abrir a 96 | **98,184352** |

Los dos modos fijos terminaron con ganancia y una ejecución intermedia terminó con pérdida. Para comprobar el caso intermedio calculé cada vuelta completa con el factor (0,9995 × 0,999) / (1,0005 × 1,001). Aquí el límite de efectivo determina la cantidad. Repetí la comprobación con una copia de control que usó 86 como mínimo de esa vela, conservando el ATR y las señales. Esa copia sirve para verificar el cálculo, sin atribuir al archivo histórico una ejecución concreta.

**Comprobación en datos de diseño sin cambiar las velas.** Probé cambios de criterio después de los primeros k cierres de emergencia en cada sentido, 19 combinaciones para BTC y 36 para ETH. Son pruebas de sensibilidad seleccionadas para buscar contraejemplos. No son estimaciones de la ejecución real. Para los dos casos mostrados repetí el cálculo completo y verifiqué el saldo uniendo las curvas sin parada en el instante del cambio, cuando la posición era cero, y aplicando de nuevo la parada del 15 % desde el máximo acumulado.

| Activo | Modo normal | Siempre al mínimo | Ejemplo mixto | Regla del ejemplo mixto |
| --- | ---: | ---: | ---: | --- |
| ETH | 10.201,58 | 9.866,32 | **9.825,20** | Primeras 14 salidas de emergencia al mínimo y las siguientes en modo normal |
| BTC | 8.943,59 | 8.774,04 | **8.953,23** | Primeras 9 en modo normal y las siguientes al mínimo |

En ETH el modo al mínimo se detuvo el 10 de junio de 2020 y la combinación el 25 de junio. En BTC la combinación se detuvo el 10 de junio y el modo normal el 20 de junio. En ETH, la diferencia calculada con los saldos sin redondear es de 41,13 USDT. La diferencia de BTC fue en el sentido opuesto. El requisito de ganar también al mínimo puede mantenerse como prueba de resistencia. No demuestra que toda ejecución intermedia sea rentable.

**Aclaración sobre las 572 salidas.** Reproduje 308 en BTC y 264 en ETH al desactivar la parada. La mediana de la distancia al mínimo fue 0,3120 % y el máximo 15,5314 %. La tabla de rendimientos de Claude corresponde a las simulaciones **con** parada del 15 %, que tuvieron 35 salidas de emergencia en modo normal y 24 al mínimo. Sin la parada, los rendimientos normales fueron −99,79 % y −97,69 % para BTC y ETH, respectivamente. Son experimentos diferentes.

## 3. Contabilidad, tamaño, salida de emergencia y parada

Con capital inicial de 10.000 por activo, el motor, el cálculo por posiciones y la suma vela a vela coincidieron en los cuatro escenarios de diseño, con y sin parada y con ambos precios de salida. No encontré diferencias materiales en efectivo, posición, ganancia realizada o valoración de la posición abierta. Sin mercado, una parada pendiente espera a la primera apertura operable. En el control sin costos, la cuenta bajó de 100 a 85. Tras una hora sin actividad y la reapertura a 70, terminó en 70 sin volver a comprar. Se cumplió la regla de ejecución.

| Escenario base | BTC | ETH |
| --- | ---: | ---: |
| Velas de diseño tras completar horas | 51.864 | 51.864 |
| Ejecuciones | 654 | 676 |
| Operaciones cerradas | 327 | 338 |
| Salidas de emergencia | 16 | 19 |
| Comisiones totales | 3.427,73 | 3.194,76 |
| Capital final | 8.943,59 | 10.201,58 |
| Caída máxima al cierre | −15,12 % | −15,10 % |
| Velas con exposición antes de la corrección | 2,9847 % | 3,1120 % |
| Velas con exposición tras la corrección | 3,0156 % | 3,1486 % |

Los capitales y las ejecuciones se conservaron. La exposición sí cambió. Esto matiza la afirmación de que las correcciones no tuvieron efecto en los resultados.

### N02 · Baja · Confirmado · Dos ventas en la misma apertura cuentan tiempos distintos

**Ubicación.** `estrategia.py`, `_simular_activo` (178–196) y `_metricas_activo` (255). La nueva marca de exposición se toma después de vender por señal y antes de vender por emergencia, incluso cuando ambas ventas se resuelven en la apertura.

**Ejemplo.** Tres velas, capital 1.000, ATR 2, compra en la segunda apertura a 100 y tercera apertura a 90, por debajo del límite de 96,05. Con señal previa 0 se vende por señal y el indicador marca 33,33 %. Con señal previa 1 se vende por emergencia y marca 66,67 %. En las dos ejecuciones la venta es a 89,955, la cuenta termina en 975,766215 y el período de tenencia es idéntico. El motivo de venta no debería cambiar la exposición. No observé este salto en las 35 salidas de emergencia de la simulación base.

### N03 · Baja · Confirmado · Un límite admitido puede detener la cuenta sin haber perdido

**Ubicación.** `riesgo.py`, `Riesgo.__post_init__` (42–44), `alcanza` y `debe_detenerse` (85–92). El margen relativo de una parte en mil millones puede abarcar toda la caída permitida.

**Ejemplo.** Con capital 1.000 y `caida_maxima=1e-10`, el umbral es 999,9999999. El motor declara la parada desde la primera vela, con 1.000 intactos y ninguna ejecución. Con `1e-8` permite empezar. Es una configuración extrema que la clase acepta. No afecta al límite habitual del 15 %.

### Control de datos · Media · Confirmado · Una entrada incompleta puede saltarse la protección

**Ubicación.** `estrategia.py`, `backtest_realista` (293–301) y `_simular_activo` (193–202). Es una debilidad previa que la nueva verificación de duplicados no cubre. `descarga.py`, `validar`, ya rechaza los datos originales incompletos. El riesgo aparece si la tabla se deteriora después o se entrega directamente al motor.

**Ejemplo.** Capital 1.000, ATR 2 y señal persistente. Tras comprar a apertura 100, la vela siguiente abre a 100 y cierra a 90 con mínimo 90. El motor vende y conserva 990. Si solo se borra ese mínimo, omite la venta incluso con cierre 90. Un cierre posterior de 110 muestra 1.023,208698 con la posición abierta. Al borrar el identificador del activo en esa fila el conjunto también pierde la vela sin avisar. No encontré esos defectos en los datos originales de diseño.

### Alcance de la réplica externa · Media · Confirmado

**Ubicación.** `auditorias/para_gemini/replica_gemini.py`, `ejecutar_backtest` (120, 142 y 170). La réplica local usa comparaciones directas y solo comprueba que el precio de emergencia sea positivo. La descripción actual exige además que esté bajo la apertura y que se considere el margen decimal. Esta diferencia se limita a la réplica auxiliar.

Al ejecutar la réplica con los datos de enero a junio de 2020 obtuve las mismas 1.330 filas del archivo de referencia. En la comparación con el motor coincidieron activo, fecha, lado, motivo, cantidad, precio y comisión. Sin embargo, al repetir H04 con los 10.000 iniciales fijos de la réplica, esta deja 8.973,04 y el motor 9.963,07. Con apertura 100 y ATR 0,01, la réplica compra y vende en la misma vela y queda en 9.970,04. El motor conserva 10.000 sin operar. La coincidencia histórica no verifica esos casos límite.

## 4. Selección de resultados y registro de variantes

La copia de `registro.db` contenía **un experimento y una variante**, `ejemplo_mes1`, con la versión anterior del motor. No permite establecer cuántas ejecuciones se hicieron fuera del registro. No encontré evidencia de ocultamiento deliberado. En bases aisladas, los cinco experimentos originales de H09 generaron los saldos 1.025, 1.000, 1.012,50, 1.000 y 1.050 sin costos, con identificadores del 1 al 5. La repetición exacta del primero devolvió el 1. El contador mostró cuatro variantes, de acuerdo con las reglas de esa prueba.

### N04 · Media · Confirmado · Se puede perder el motivo y la fecha de una venta

**Ubicación.** `registro.py`, `_huella` (69–79), `huella_datos` (96–99) y `correr_experimento` (135–155). Se redondean las entradas a ocho decimales. Si el identificador ya existe, la comprobación posterior solo compara capitales finales. Un saldo igual puede corresponder a operaciones diferentes.

**Ejemplo artificial con costos predeterminados.** Capital 1.000. Tres aperturas de 1, 1 y 0,9945. Señales 1, 0 y 0. La segunda vela toca y cierra en 0,9945. Cambié únicamente el ATR suministrado.

| ATR | Venta del motor | Salidas de emergencia | Capital final | Identificador |
| --- | --- | ---: | ---: | ---: |
| 0,003 | Segunda vela, por emergencia | 1 | 991,520970 | 1 |
| 0,003000004 | Tercera vela, por señal | 0 | 991,520970 | 1 |

Quedó una sola fila con una salida de emergencia. El segundo resultado no se guardó ni generó aviso. Esta prueba usa precisión artificial, sin evidencia de que ocurriera en BTC o ETH durante el período analizado. Al cambiar el capital final lo suficiente en otro control, la nueva comprobación sí lanzó una excepción.

### N05 · Alta · Confirmado · Dos reglas de señal diferentes pueden contarse como una

**Ubicación.** `registro.py`, `contar_intentos` (166–183). Para un mismo nombre, parámetros y riesgo se toma el máximo de entradas distintas observadas sobre un mismo conjunto de velas. Ese máximo puede ser menor que el número de versiones de la regla que se ensayaron. El riesgo afecta la corrección estadística prevista para la etapa 3.

**Ejemplo con costos predeterminados.** Dos días distintos con tres precios idénticos por día, 100, 100 y 110, ATR 2 y capital 1.000. Bajo el mismo nombre y parámetros, la regla A compra si el cierre es al menos 100 y la regla B si es menor de 100.

| Orden | Día | Regla | Capital final | Experimentos guardados | Variantes contadas |
| ---: | ---: | --- | ---: | ---: | ---: |
| 1 | 1 | A | 1.023,208698 | 1 | 1 |
| 2 | 2 | B | 1.000 | 2 | **1** |
| 3 | 1 | B | 1.000 | 3 | 2 |
| 4 | 2 | A | 1.023,208698 | 4 | 2 |

Después de la segunda prueba ya se conocían los resultados de dos reglas opuestas. El contador solo detectó la segunda cuando se repitió sobre las fechas de la primera. Para respetar la decisión del proyecto, cambiar de período debe conservar la identidad de una regla y cambiar de regla debe distinguirse aunque el período sea otro.

### N06 · Baja · Confirmado · Un mismo riesgo puede contarse dos veces

**Ubicación.** `registro.py`, `_json` (54–55), `correr_experimento` (139–150) y `contar_intentos` (180–183). El nuevo conteo agrupa por el texto del riesgo. El entero 2 y el decimal 2,0 se almacenan de forma distinta.

**Ejemplo.** Repetí las siete velas de N01 con `Riesgo(multiplo_atr=2)` y `Riesgo(multiplo_atr=2.0)`. Ambas pruebas terminaron en 113,539928 con las mismas ejecuciones. El registro devolvió dos identificadores y contó dos variantes. En cambio, pasar realmente del 1 % al 2 % de riesgo sí debe contar como variante nueva.

## 5. Seguridad

**Sin indicios de claves expuestas en el alcance local revisado.** Verifiqué el código de operaciones y registro, los datos descriptivos del experimento, las exclusiones de Git y los nombres y marcadores de credenciales en las tres revisiones locales. El registro figura entre los archivos versionados. No inspeccioné credenciales, archivos privados de configuración ni el servicio remoto de GitHub. No puedo certificar el contenido remoto.

## Criterio de cierre

El motor reproduce las ejecuciones de referencia y supera los controles originales de costos y riesgo. El dictamen se apoya sobre todo en N01 y N05. El primero invalida el intervalo de resultados que se atribuye a los dos modos de venta. El segundo permite subestimar cuántas reglas se evaluaron. N04 muestra además una pérdida silenciosa de información en el registro.

Para la siguiente revisión comprobaría que el informe distinga una prueba de resistencia de una garantía sobre el saldo, que dos reglas distintas cuenten aunque se apliquen en fechas diferentes y que el registro no acepte como idénticas ventas con fecha o motivo distintos. Las demás incidencias están separadas por gravedad para que puedan verificarse individualmente.

**Dictamen: tarea 11 no aprobada.**
