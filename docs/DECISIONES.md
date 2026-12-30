# Decisiones

La más reciente va arriba. Una decisión no se borra: si cambia, se agrega otra que la reemplaza.

| Fecha | Decisión | Razón |
| --- | --- | --- |
| 2026-12-29 | **Kaiser aprueba las reglas de la ronda 3** (`HIPOTESIS_RONDA3.md`). Son para la estrategia de tendencia: otra estrategia necesitaría las suyas | Antes de ver un resultado con datos reales. ChatGPT las había aprobado en su tercera auditoría |
| 2026-12-29 | Al cerrar cada etapa se sigue en un chat nuevo, en Claude y en ChatGPT. Lo que hace falta saber para seguir queda en `RELEVO.md` | Lo pidió Kaiser. Un chat muy largo se resume solo, y en cada resumen se pueden perder detalles |
| 2026-12-29 | La ronda 3 se corre en dos etapas. La primera responde si el modelo ayuda y si gana dinero, se guarda y no se toca. Si después una de las ocho pruebas no se puede completar, el modelo no entra al sistema | Lo pidió ChatGPT (hallazgo R3S-03). Así nadie tiene que escoger qué hacer después de ver un resultado. Es parte de las reglas aprobadas |
| 2026-12-29 | El control que mide la suerte sortea la moneda que presta sus datos. El del mismo puesto queda como comprobación aparte | El anterior dejaba ver qué moneda era la original (hallazgo R3S-01) |
| 2026-12-28 | Las reglas de la ronda 3 se corrigen antes de pedir la aprobación de Kaiser. La segunda propuesta separa si el modelo ayuda de si entra al sistema, y dice de antemano cómo se aplican las ocho pruebas | ChatGPT no aprobó la primera: podía dejar entrar un modelo que pierde dinero, y dejaba decisiones para después de ver el resultado (hallazgos R3R-01 y R3R-09) |
| 2026-12-28 | La ronda 2 queda cerrada. Se descarta esa forma de usar 30 monedas, no la idea de usar más monedas | ChatGPT repitió todas las cifras y sostuvo el veredicto. También mostró que muchas monedas entran a la lista cuando su tendencia ya empezó. Está en `RESULTADOS_RONDA2.md` |
| 2026-12-27 | Se descarta repartir el riesgo entre 30 monedas. La vara para medir la ronda 3 sigue siendo la regla con BTC y ETH, que tampoco está aprobada | Es lo que dicen las reglas aprobadas para *no mejora*. Sharpe de 0,91 contra 1,38, y el intervalo de la diferencia queda completo por debajo de cero. Está en `RESULTADOS_RONDA2.md` |
| 2026-12-27 | Las cinco observaciones menores de la sexta auditoría se corrigen cuando se vuelva a usar ese código. Están en `DETALLES_RONDA2.md` | La aprobación valía para una versión exacta. Y mientras ChatGPT revisa el veredicto, el código debe quedar igual al que lo produjo (observaciones B25 a B29) |
| 2026-12-27 | Las ocho pruebas no se repiten: se quita la opción de hacerlo. Reemplaza las dos decisiones del mismo día sobre repetir la corrida y sobre contar otra variante por cada versión | Cada forma de repetir abría un hueco (hallazgos R5-01 y R5-02 de ChatGPT). Si algún día hace falta otra validación, será otra decisión de Kaiser, con su auditoría, una variante más y los rendimientos de la anterior |
| 2026-12-27 | El resultado se guarda completo en `registro.db` antes de mostrarlo | Así una corrida que se corta no dejó ver nada, y se puede volver a hacer sin que nadie haya escogido (hallazgo R5-02). El registro anota también las que se cortaron |
| 2026-12-27 | Dos mejoras de la descarga quedan para la próxima vez que se baje algo. Están en `DETALLES_RONDA2.md` | Cambiar ahora esos archivos obligaría a repetir la descarga, y los datos ya están revisados (observaciones B22 y B23) |
| 2026-12-27 | Una cuenta que no se movió en todo un período tiene Sharpe 0. El intervalo de la diferencia con BTC y ETH se calcula también sin esos remuestreos, y vale el límite más bajo. Está en `HIPOTESIS_RONDA2.md` | Kaiser la aprobó antes de ver un resultado. Las reglas no lo decían, y así el caso nunca ayuda a la estrategia (hallazgo R4-03 de ChatGPT) |
| 2026-12-27 | Repetir la corrida con datos reales exige una decisión de Kaiser, con su motivo. Cada una autoriza una sola corrida | La protección anterior se podía saltar con dos corridas a la vez, o si fallaba al guardar (hallazgo R4-01) |
| 2026-12-27 | Cada versión del código o de las listas con que se corran las ocho pruebas suma una variante, aunque el cambio sea técnico | Es lo que piden las reglas para un cambio posterior a un resultado, sin tener que decidir de qué tipo es (hallazgo R4-04) |
| 2026-12-26 | En la prueba 4, lo que el rival no puede vender cuenta dentro de su proporción fija. Reemplaza la parte de la decisión del mismo día que lo dejaba comprar con todo el efectivo | Es lo que ya decían las reglas: una proporción fija, y el resto en efectivo (hallazgo R3-01 de ChatGPT) |
| 2026-12-26 | La validación solo acepta los ocho archivos de datos que ya se revisaron, y no se corre otra vez si ya hay un resultado | Así un error que quede en la descarga no puede llegar al resultado (hallazgo R3-03) |
| 2026-12-26 | El orden de las filas en un archivo de Binance no importa: el programa las ordena | Cada una trae su hora, y ordenarlas no esconde nada (observación B06) |
| 2026-12-26 | El rival de la prueba 4 decide cada hora con lo que se sabe en esa hora, y conserva hasta el final lo que no puede vender. Reemplaza la decisión del mismo día sobre el rival | La primera corrección miraba si una moneda volvería a operar en el mes (hallazgo R2-02 de ChatGPT). Conservarla a su último precio es lo que ya decían las reglas |
| 2026-12-26 | Una vela sin operaciones debe ser plana, sin volumen y al precio del cierre anterior. Si no, la descarga se detiene | El programa la reemplaza por una hora plana, y podría esconder un stop (hallazgo R2-01) |
| 2026-12-26 | La descarga revisa todas las velas en cada corrida, también las ya guardadas, y la validación comprueba que los archivos no hayan cambiado | Un informe perdido no debe convertir en buenos unos datos rechazados (hallazgo R2-03) |
| 2026-12-26 | Una cifra indefinida detiene la validación | No es una prueba aprobada ni una fallada (observación B03) |
| 2026-12-26 | Kaiser aprueba que la prueba 3 exija superar a 995 de 1.000 calendarios al azar, y no a 950. Reemplaza la decisión del 25 de diciembre | Con 950 la suerte pasaba 9 de cada 100 veces, y con 995 pasa 3. Se decidió antes de ver un resultado con datos reales. Con 996 daría casi lo mismo, y 995 se había fijado antes de comprobarlo |
| 2026-12-26 | Una vela imposible detiene la descarga. Reemplaza lo que decía `DETALLES_RONDA2.md`, que la dejaba como una hora sin operaciones | Descartarla puede esconder un stop (hallazgo H02 de ChatGPT). Es la misma razón de la decisión del 24 de diciembre sobre datos incompletos |
| 2026-12-26 | El rival de la prueba 4 solo compra y vende cuando hay mercado | Con un precio que no existe podía perder lo que en realidad habría ganado, y eso favorecía a la estrategia (hallazgo H07) |
| 2026-12-26 | Un mes sin monedas, o una señal corrida a un puesto que no existe, detiene la validación | Las reglas no dicen qué hacer, y no se improvisa a mitad de una prueba (hallazgo H04) |
| 2026-12-26 | Cada experimento de la ronda 2 guarda también las listas completas y el código de las pruebas con que se hizo | Dos validaciones distintas no deben parecer la misma (hallazgo H08) |
| 2026-12-25 | La cuenta única tiene su propio motor, `cartera.py`. El de la ronda 1 no se toca | Los resultados de la ronda 1 se pueden repetir igual, y el registro no los cuenta otra vez |
| 2026-12-25 | Los casos que las reglas no describen quedan en `DETALLES_RONDA2.md`, escritos antes de ver un resultado | El archivo de reglas aprobado no se edita |
| 2026-12-25 | La prueba 3 se queda en 950 de 1.000, aunque el ensayo mostró que es más fácil de lo previsto. ChatGPT la revisa antes de correr nada | Ninguna decisión depende solo de ella: las ocho juntas no dejaron pasar ninguno de 200 mercados sin ventaja |
| 2026-12-25 | Los .zip de Binance se verifican y se leen, pero no se guardan | Son decenas de miles, y `datos/` está en OneDrive |
| 2026-12-25 | `numba` es opcional | El motor corre unas 100 veces más rápido con él, y da lo mismo sin él |
| 2026-12-25 | Kaiser aprueba las reglas de la ronda 2 (`HIPOTESIS_RONDA2.md`), con tres niveles para decidir si las 30 monedas se quedan | Antes de probar nada. ChatGPT pedía un solo nivel, con evidencia fuerte. En una simulación, una mejora real solo lo alcanzó entre 22 y 38 veces de cada 100 |
| 2026-12-25 | El proyecto incluye ML, más datos del mercado y noticias, y avanza por rondas dentro de la etapa 3. En cada una entra una sola cosa, y se queda si mejora al sistema anterior | Es el alcance del documento V3.0. Así se sabe qué aporta cada parte |
| 2026-12-25 | El bot se construye cuando el sistema completo apruebe el examen final. Reemplaza la propuesta de probarlo ya con la señal de FVG | Tendrá que leer en vivo los mismos datos que use ese sistema, y todavía no se sabe cuáles son |
| 2026-12-25 | Cripto sigue siendo el mercado del proyecto. Otros mercados quedan para una ronda opcional al final | Tiene datos gratuitos y detallados, y el motor ya está hecho para él. No es el más fácil ni el más seguro |
| 2026-12-25 | Los meses del documento V3.0 dejan de ser un calendario de estudio. Cada ronda trae una lección corta de estadística o de ML | Kaiser quiere aprender esas dos partes sin frenar el proyecto |
| 2026-12-24 | Se corrige la prueba 2: la cuenta empieza de cero en 2023, pero la señal conoce la historia anterior. Tendencia queda en 5 de 8 y sigue descartada. Reemplaza la razón de la decisión siguiente | Es lo que decía la regla aprobada, y el código no la cumplía (hallazgo H14-01 de ChatGPT). El límite de 70 % no cambió |
| 2026-12-24 | Editar el código de una estrategia sin cambiar su señal no cuenta como otra variante. Si el registro tiene una variante que la validación no incluye, la validación se detiene | La prueba 6 debe usar tantos resultados como intentos (hallazgo H14-02) |
| 2026-12-24 | Se descartan tendencia (4 de 8) y FVG (0 de 8). El examen final no se abre | Era la regla acordada antes de probar. Tendencia falló la prueba 2 por poco, y el límite no se ajusta |
| 2026-12-24 | Kaiser aprueba las dos hipótesis y sus ocho pruebas | Antes de ver resultados |
| 2026-12-24 | Los informes de ChatGPT se escriben en el chat y solo Claude actualiza `auditorias/`. Reemplaza el permiso anterior de Codex para guardar su informe | Así ChatGPT no necesita permiso de escritura en la carpeta |
| 2026-12-24 | El motor rechaza datos incompletos en lugar de saltárselos: velas sin activo, sin fecha, faltantes o con precios imposibles | Una vela perdida puede ocultar una salida de emergencia (tercera auditoría) |
| 2026-12-24 | La prueba de stops de la etapa 3 exige ganar vendiendo todos al mínimo de la vela y, además, en el 95 % de 1.000 mezclas al azar. Reemplaza la decisión de más abajo sobre el mínimo de la vela | Vender siempre al mínimo no es el peor caso: una mezcla puede terminar peor (segunda revisión de ChatGPT) |
| 2026-12-24 | La función de cada estrategia se escribe con nombre en un archivo, y sus números van en `parametros` | Así el registro detecta cualquier cambio en la señal y no cuenta variantes de menos |
| 2026-12-24 | La tarea 11 se cierra cuando cada hallazgo está corregido o descartado con prueba y ninguno confirmado de gravedad alta o media queda abierto | Es el criterio del plan maestro. Una auditoría siempre puede encontrar algo menor |
| 2026-12-24 | Codex solo lee y audita. No modifica el proyecto, salvo para guardar su informe en `auditorias/` | Solo una IA cambia el código, para que haya una única versión del sistema |
| 2026-12-24 | En la etapa 3, una estrategia debe ganar también cuando cada stop se vende al mínimo de la vela | Con velas de 1 hora no se sabe si el precio saltó por debajo del stop. En la señal de ejemplo, ese supuesto cambia a ETH de +2,02 % a −1,34 % |
| 2026-12-24 | Cambiar los límites de riesgo cuenta como probar otra variante; cambiar los costos o el período, no | Con el riesgo también se puede elegir "la que mejor salió" (hallazgo H10 de ChatGPT) |
| 2026-12-24 | No se compra si el stop no queda por debajo del precio de mercado | La compra se cerraría en el acto y perdería más de lo planeado (hallazgo H05) |
| 2026-12-23 | Cada activo tiene su propia cuenta simulada de 10.000 USDT | Permite ver qué aporta cada uno. Repartir el capital entre los dos se decide después |
| 2026-12-23 | Tras una salida por stop, no se vuelve a comprar hasta que la señal se apague | Sin esta regla, el bot recompraría en la vela siguiente con la misma señal que acaba de fallar |
| 2026-12-23 | La parada por caída de 15 % es definitiva | Volver a encender el sistema debe ser una decisión de Kaiser, no automática |
| 2026-12-23 | Las horas sin velas se completan con precio plano y volumen cero, y el backtest no puede operar en ellas | Mantiene la grilla regular de la plataforma sin simular compras que eran imposibles |
| 2026-12-23 | Claude escribe la lógica de señales, backtest y riesgo; Kaiser la aprueba. Reemplaza la regla anterior de `CLAUDE.md` | A Kaiser le falta tiempo para escribirla él mismo |
| 2026-12-23 | Los datos se guardan en dos archivos: diseño (hasta noviembre de 2025) y examen (desde diciembre de 2025) | Así es difícil usar el examen final por accidente |
| 2026-12-23 | Los huecos se reportan y no se rellenan al descargar | Rellenar es una decisión, y debe tomarse viendo cuántos son |
| 2026-12-23 | El delta se calcula con el volumen comprador de cada vela | Binance ya lo publica, y evita descargar ticks |
| 2026-12-23 | Simulación de 90 días y al menos 30 operaciones | Con pocas operaciones no hay qué comparar (observación de ChatGPT) |
| 2026-12-23 | Modo demo de Binance en lugar de la testnet | La testnet reinicia los saldos cada mes |
| 2026-12-23 | Comprado o fuera, sin ventas en corto | En spot no se puede vender lo que no se tiene |
| 2026-12-23 | Velas de 1 hora | En velas de 5 minutos los costos estimados pesan demasiado |

## Pendientes

- Comisión real de la cuenta de Binance (antes de la etapa 4). Mientras tanto se usa 0,10 %.
- Guardar `.env` fuera de OneDrive, que copiaría las claves a la nube (antes de la tarea 16).
