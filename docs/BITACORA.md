# Bitácora

Lo más reciente va arriba. Una entrada por entrega.

## 2026-12-30: la ronda 3 pasa su segundo control

- Kaiser subió el programa a GitHub a las 11:58 (versión `c8ed5d9`). Claude comprobó que los 88 archivos fueran los mismos, y desde esa copia corrió los 800 mercados reservados, una sola vez.
- **Pasa.** Salieron 16 mejoras demostradas de 400 sin tendencias, y 15 de 400 con datos de otro mercado. El máximo era 29 en cada grupo. Ahí los datos no dicen para dónde va el precio: es lo que deja pasar la suerte, cerca de 4 de cada 100 veces.
- Las 800 decisiones se recalcularon aparte, y cuatro mercados se rehicieron completos con otro código. Todo coincide.
- No se cambió ninguna línea del programa. Nadie ha calculado nada de esta ronda con datos reales, y el examen final sigue cerrado.
- **Queda cerrada la tarea R3.4.** Sigue la auditoría de ChatGPT. El mensaje está en `auditorias/para_chatgpt/`.

## 2026-12-30: el programa de la ronda 3

- **El programa definitivo está terminado.** Le pone una nota a cada señal, arriesga según la nota y decide si eso mejora la cuenta. Se escribió siguiendo las reglas, aparte del programa con que se ensayaron. Nadie ha calculado nada de esta ronda con datos reales.
- **El motor recibe el riesgo de cada señal como un dato más.** Si todas arriesgan lo normal, da lo mismo que antes hasta el último decimal: en 1.551 cuentas inventadas y en las 14 de la ronda 2, rehechas con los datos reales en una copia del registro.
- **Corregidas las cinco observaciones pendientes de la ronda 2** (B25 a B29). Cada una tiene una prueba que falla sin la corrección. El veredicto de la ronda 2 no cambia.
- **Pasa el primer control:** da lo mismo que el programa de ensayo en los 280 mercados.
- **Ensayo general:** la corrida completa terminó bien tres veces con la descarga de Kaiser y precios inventados, y dio lo mismo al rehacerla por otro camino.
- **Tres decisiones nuevas** en `DECISIONES.md`: subir el programa antes y después de los 800 mercados reservados, repetir esos mismos si hay que corregir algo, y guardar en el proyecto todo programa que sostenga una decisión.
- `tests_ronda2.py` pasa de 113 a 123 pruebas, y `tests_ronda3.py`, de 22 a 51. Se plantaron 182 errores en el programa, de a uno, y las pruebas los notan todos.
- Nuevo: `DETALLES_RONDA3.md`, y cuatro herramientas más en `auditorias/herramientas/`.
- Falta que Kaiser suba el programa a GitHub. Después Claude corre los 800 mercados reservados, y ChatGPT audita. El examen final sigue cerrado.

## 2026-12-29: Kaiser aprueba las reglas de la ronda 3

- **Las reglas quedan aprobadas,** antes de calcular nada con datos reales. Desde ahora el texto no se cambia.
- Lo que sigue es el programa definitivo, que ChatGPT audita antes de la única corrida.
- Nuevo: `RELEVO.md`, con lo que hace falta saber para seguir en un chat nuevo.
- Nuevo: `auditorias/herramientas/`, con los dos programas de comprobación que hasta ahora solo estaban en el espacio de trabajo de Claude. Uno planta errores en el código para ver si las pruebas los notan. El otro rehace un mercado inventado siguiendo solo las reglas escritas.

## 2026-12-29: ChatGPT aprueba las reglas de la ronda 3

- **Aprobadas en la tercera auditoría,** sin nada abierto de gravedad alta o media.
- Dejó siete precisiones de gravedad baja. Las siete se repitieron y ya están en las reglas, el programa de ensayo y sus pruebas. Ninguna cambia una regla para decidir, un número escogido ni un resultado.
- Una era un error de Claude: decía que las correcciones anteriores no habían movido ninguna cifra en 1.400 mercados, y en uno cambió el último decimal.
- El examen final sigue cerrado, y las semillas reservadas, sin usar.

## 2026-12-29: las reglas de la ronda 3, segunda corrección

- ChatGPT tampoco aprobó la segunda propuesta. De los trece problemas anteriores da nueve por resueltos, y encontró cinco de gravedad media. Ninguno es usar el futuro. Los cinco se repitieron con mercados inventados y están corregidos.
- **El más importante:** el control que mide la suerte dejaba ver qué moneda era la original. Ahora la moneda que presta sus datos se decide por sorteo. Con él, la suerte pasa 23 de 600 veces.
- Una cifra indefinida podía terminar en un veredicto. Ahora detiene el programa.
- *Mejora demostrada* quiere decir que mejoró el reparto del riesgo. No prueba que el modelo reconozca las buenas operaciones.
- El anexo dice cómo se sortean los costos, qué rehace cada variante y qué pasa si una de las ocho pruebas no se puede completar.
- El ensayo se repitió con 2.600 mercados inventados. Lo que no debía cambiar salió igual.
- `tests_ronda3.py` pasa de 15 a 22 pruebas. De 66 errores plantados detecta 65, y el otro no cambia ninguna nota.
- Los siete datos, el modelo, el período y las condiciones para decidir no cambiaron. Nadie calculó una nota con datos reales, y el examen final sigue cerrado.
- Falta que ChatGPT revise esta versión y que Kaiser la apruebe.

## 2026-12-28: las reglas de la ronda 3, corregidas

- ChatGPT no aprobó la primera propuesta. Encontró trece problemas, cuatro de gravedad alta. Los trece se repitieron con mercados inventados y están corregidos.
- **El más importante:** las reglas podían dejar entrar un modelo que pierde dinero, solo porque pierde menos. Ahora son dos preguntas: si el modelo ayuda, y si entra al sistema.
- El programa de ensayo no usaba los meses de octubre a diciembre de 2019, y uno de sus escenarios usaba datos de fechas posteriores. Los dos errores eran de Claude. El ensayo se repitió con 2.000 mercados nuevos.
- Cuando ningún dato sirve, la suerte pasa 33 de 600 veces en un escenario y 18 de 600 en el otro. Un dato que distingue mucho se demuestra 45 de cada 100.
- ChatGPT propuso medir directamente si las notas aciertan. Se comparó, y no detecta más que la regla propuesta. Queda como información.
- Las reglas dicen ahora cómo se aplican las ocho pruebas a un modelo que aprende cada mes.
- Nuevo: `tests_ronda3.py`, con 15 pruebas del programa de ensayo. Se le plantaron 39 errores, de a uno, y detecta 38. El otro no cambia ninguna nota.
- Nadie calculó una nota ni miró los siete datos en el mercado real. El examen final sigue cerrado.
- Falta que ChatGPT revise esta versión y que Kaiser la apruebe.

## 2026-12-28: se cierra la ronda 2 y se proponen las reglas de la ronda 3

- ChatGPT repitió todas las cifras de la ronda 2, intentó tumbar el veredicto y lo sostuvo. **La ronda 2 queda cerrada.**
- Encontró tres imprecisiones, ya corregidas. La principal es de Claude: la segunda versión del motor no usaba los costos que recibe, y el documento no decía que hubo que ajustarla para comprobar una de las 14 cuentas. Las cifras oficiales no cambian.
- `RESULTADOS_RONDA2.md` tiene una sección nueva, «Qué no permite concluir».
- `tests_ronda2.py` sigue con 113 pruebas. Dos son más exigentes: ahora fallan si la segunda versión del motor no usa los costos que recibe.
- **`HIPOTESIS_RONDA3.md` propone las reglas del aprendizaje automático:** un modelo sencillo le pone una nota a cada señal, y la nota decide cuánto se arriesga. Falta la crítica de ChatGPT y la aprobación de Kaiser.
- Las reglas se escogieron y se ensayaron solo con mercados inventados, casi 4.000. Nadie calculó una nota ni miró los siete datos en el mercado real.
- Un hallazgo del ensayo: con el primer criterio, el modelo aprobaba por suerte 9 de cada 100 veces cuando las tendencias van por épocas. Por eso ahora se exigen dos condiciones contra la suerte.
- El examen final sigue cerrado.

## 2026-12-27: ronda 2, el veredicto

- ChatGPT aprobó el motor en su sexta auditoría, versión `b03beb3`. Dejó cinco observaciones menores que no impedían correr. El código no se tocó, porque la aprobación valía para esa versión exacta.
- Antes de correr se comprobó que el código, los ocho archivos de datos y el registro fueran los que revisó ChatGPT.
- **Las ocho pruebas se corrieron con los datos reales, una sola vez.** Aprueba 6 de 8: falla contra comprar y mantener (4) y la corrección por intentos (6).
- **Repartir el riesgo entre 30 monedas no mejora la estrategia, y esa versión se descarta.** Sharpe de 0,91 contra 1,38 con solo BTC y ETH.
- Las cuentas se rehicieron desde las velas con otro código, y las 14 coinciden. Las estadísticas también.
- `registro.db` tiene ahora 43 experimentos y 27 variantes, y guarda el resultado completo. Los dos `.csv` del resultado se suben a GitHub, con una excepción en `.gitignore`.
- `AGENTS.md` ahora deja que ChatGPT rehaga esas mismas cuentas en una carpeta temporal, para intentar tumbar el veredicto. Probar otra versión sigue prohibido.
- El examen final sigue cerrado. El detalle está en `RESULTADOS_RONDA2.md`.

## 2026-12-27: ronda 2, quinta auditoría

- ChatGPT confirma las trece correcciones anteriores. No encontró ningún error en las compras, los costos ni la contabilidad, ni nada que afecte la primera corrida. Aun así no aprueba, por dos problemas medianos de lo que pasaría al repetirla. También hizo nueve observaciones menores. Los once puntos se repitieron con las mismas cifras.
- **Las ocho pruebas ya no se pueden repetir.** Se quitó la opción. Los dos problemas venían de ahí, y con eso dejan de existir.
- Nuevo: `correr_ronda2.py`, la única corrida con los datos reales. Guarda el resultado completo en `registro.db` antes de mostrarlo. Si se corta antes, solo queda anotado que empezó, y nadie vio nada.
- Un rendimiento diario que solo es redondeo ya no puede dar un Sharpe enorme.
- Dos observaciones sobre la lectura de los archivos quedan para la próxima descarga. Corregirlas ahora obligaría a repetirla, y los datos ya están revisados. Se comprobó que no afectan los datos actuales.
- `tests_ronda2.py` pasa de 111 a 113 pruebas. Los 1.200 mercados inventados se corrieron otra vez, y no cambió ninguna cifra.
- Las reglas, los límites, el motor de la cuenta, los datos y `registro.db` no cambiaron.
- Falta que ChatGPT revise. El detalle está en `auditorias/2026-12-27-chatgpt-motor-ronda-2-quinta.md`.

## 2026-12-27: ronda 2, cuarta auditoría

- ChatGPT confirma las seis correcciones anteriores, y no encontró ningún error grave. Comparó todas las reglas con el código y reconstruyó las listas y los datos por su cuenta: coinciden. Aun así no aprueba, por cuatro problemas medianos. También hizo nueve observaciones menores. Los trece puntos se repitieron y están corregidos.
- La corrida única se podía saltar. Ahora se reserva antes de calcular, y todo lo que se ve queda escrito en `resultados/ronda2.txt`.
- Las velas de la ronda 1 no tenían su huella fijada, y la prueba 6b las usa. Ya la tienen.
- Una cuenta quieta tenía Sharpe 0 sin que ninguna regla lo dijera. Kaiser aprobó la regla, y decide el cálculo más exigente.
- Cambiar una regla después de un resultado no sumaba otra variante. Ahora suma.
- Al revisar esas correcciones, Claude encontró dos huecos parecidos. Un cambio en el código de la ronda 1 tampoco se contaba, y con un `registro.db` vacío la validación corría igual. También están cerrados.
- `tests_ronda2.py` pasa de 102 a 111 pruebas. Los 1.200 mercados inventados se corrieron otra vez, y no cambió ninguna cifra.
- Los límites, el motor de la cuenta y `registro.db` no cambiaron.
- Kaiser repitió la descarga con esta versión, y dio los mismos ocho archivos. Falta que ChatGPT revise. El detalle está en `auditorias/2026-12-27-chatgpt-motor-ronda-2-cuarta.md`.

## 2026-12-26: ronda 2, tercera auditoría

- ChatGPT confirma las seis correcciones anteriores, los datos y el límite de 995, pero no aprueba. Encontró tres problemas más y tres observaciones menores. Los seis se repitieron y están corregidos.
- Dos eran del rival de la prueba 4. No contaba como invertido lo que no podía vender, así que podía pasarse de su proporción. Y el resultado de una proporción cambiaba según qué otras se calcularan con ella.
- El tercero era de la descarga: aceptaba un archivo guardado con una fracción de operación. En los datos reales no hay ninguna.
- La validación solo acepta los ocho archivos de datos que ya se revisaron, y se niega a correr si ya hay un resultado.
- `tests_ronda2.py` pasa de 94 a 102 pruebas. Los 1.200 mercados inventados se corrieron otra vez: solo cambió uno, que ya no aprueba la prueba 4.
- El límite de 995, las reglas, el motor de la cuenta y `registro.db` no cambiaron.
- Kaiser repitió la descarga con esta versión, y dio los mismos ocho archivos. Falta que ChatGPT revise. El detalle está en `auditorias/2026-12-26-chatgpt-motor-ronda-2-tercera.md`.

## 2026-12-26: ronda 2, segunda auditoría

- ChatGPT respalda el límite de 995 y da por cerrados ocho de los diez puntos, pero no aprueba. Encontró tres problemas más y tres observaciones menores. Los seis se repitieron y están corregidos.
- El más importante lo introdujo Claude al corregir el rival de la prueba 4: decidía el primer día del mes sabiendo si una moneda iba a volver a operar. Ahora decide con lo que se sabe en cada hora.
- Una vela sin operaciones pero con volumen podía esconder un stop. Ahora detiene la descarga. Kaiser la repitió con esta versión: no hay ninguna en los 711 pares, y los datos salieron idénticos.
- La descarga revisa otra vez todo lo guardado en cada corrida, y la validación comprueba que los archivos no hayan cambiado.
- `tests_ronda2.py` pasa de 87 a 94 pruebas. Los 1.200 mercados inventados se corrieron otra vez con el código corregido, y todas las cifras guardadas salieron iguales.
- El límite de 995, las reglas, el motor de la cuenta y `registro.db` no cambiaron.
- Falta que ChatGPT revise. El detalle está en `auditorias/2026-12-26-chatgpt-motor-ronda-2-segunda.md`.

## 2026-12-26: ronda 2, correcciones de la auditoría

- Kaiser corrió la descarga: 711 pares, 573 monedas distintas y 36 elegidas cada mes, hasta noviembre de 2025. Los datos están bien.
- ChatGPT no aprobó el motor y encontró diez fallas, dos de gravedad alta. Las diez se repitieron. Nueve están corregidas, cada una con su prueba.
- Ninguna cambia los datos descargados. Se comprobó con el código corregido: las listas salen idénticas.
- La décima es la prueba 3, que dejaba pasar demasiadas reglas sin ventaja. Kaiser aprobó exigir 995 calendarios superados y no 950. En 1.000 mercados nuevos sin ventaja, la suerte pasa 3 de cada 100 veces, y antes 9. En 200 con ventaja, la reconoce 82 de cada 100, y antes 94.
- Kaiser repitió la descarga con el programa corregido. Los datos salieron idénticos.
- `tests_ronda2.py` pasa de 75 a 87 pruebas. Los módulos de la ronda 1 y `registro.db` no cambiaron.
- El programa de las ocho pruebas se corrió completo con la descarga real y precios inventados, para que no falle a mitad de camino el día que cuente.
- Nadie ha corrido la estrategia con las 30 monedas reales. El detalle está en `auditorias/2026-12-26-chatgpt-motor-ronda-2.md`.

## 2026-12-25: ronda 2, descarga y motor listos

- Las reglas aprobadas están en GitHub desde las 19:58, antes de que existiera el código.
- Nuevos: `descarga_ronda2.py`, `monedas.py`, `cartera.py`, `validacion_ronda2.py`, `ensayo_ronda2.py` y `tests_ronda2.py` (75 pruebas). Los módulos de la ronda 1 y `registro.db` no cambiaron.
- El motor nuevo repite al centavo los dos resultados de la ronda 1.
- Ensayo en 200 mercados inventados sin ventaja: ninguno aprueba las ocho pruebas. El máximo acordado era 10.
- El ensayo mostró que la prueba 3 deja pasar 13,5 % de los mercados sin ventaja, y no 6 % como decían las reglas. No se cambió ningún límite. ChatGPT debe revisarlo antes de que haya un resultado.
- `docs/DETALLES_RONDA2.md` dice qué hace el programa en los casos que las reglas no describen.
- Falta que Kaiser corra la descarga y que ChatGPT audite. Nadie ha corrido la estrategia con las 30 monedas reales.

## 2026-12-25: las reglas de la ronda 2, corregidas

- ChatGPT encontró seis fallas en la propuesta, cuatro de gravedad alta. Las seis se comprobaron y se corrigieron antes de probar nada.
- La más importante: la prueba contra el azar trataba las 30 monedas como independientes. En mercados inventados aprobaba 32 de cada 100 reglas sin ninguna ventaja. La nueva aprueba 6.
- La ronda 1 tenía el mismo defecto en pequeño. Se repitió bien y el resultado no cambia.
- El detalle está en `auditorias/2026-12-25-chatgpt-reglas-ronda-2.md`.
- Kaiser aprobó la versión corregida el mismo día. No se ha probado ninguna estrategia con ella.

## 2026-12-25: reglas de la ronda 2, sin probar nada

- Kaiser aprobó seguir por rondas en la etapa 3. La ruta está en `docs/PLAN.md`.
- `docs/HIPOTESIS_RONDA2.md` propone probar la misma tendencia con unas 30 monedas en una sola cuenta. Cambian las pruebas 4, 5 y 6, y el archivo dice en qué son más fáciles que las de la ronda 1.
- El archivo de Binance tiene más de 700 pares contra USDT. 83 no deben entrar, y desde junio de 2026 también hay acciones vendidas como fichas. Solo se miraron nombres y fechas, ningún precio.
- No cambió ningún programa ni `registro.db`.
- Falta que ChatGPT critique las reglas y que Kaiser las apruebe.

## 2026-12-24: tarea 14 cerrada, con una corrección

- ChatGPT repitió la validación y ratificó el veredicto: las dos estrategias se descartan.
- Encontró un error de Claude en la prueba 2: el código borraba la historia anterior a 2023. Corregido, tendencia pasa de 4 a 5 pruebas de 8 y sigue descartada.
- El registro contaba dos veces el ejemplo del Mes 1. Ahora son 17 variantes y no 18.
- Los demás resultados no cambiaron, y ningún límite se movió.
- `tests_motor.py` pasa a 52 pruebas y `tests_validacion.py` a 23. Las nuevas fallan con el código anterior.
- El detalle está en `auditorias/2026-12-24-chatgpt-tarea-14.md`. Falta que Kaiser decida si se construye el bot en modo demo.

## 2026-12-24: etapa 3, primer veredicto

- Nuevos: `estrategias.py`, `validacion.py` y `tests_validacion.py` (21 pruebas).
- Las dos estrategias se descartan. Detalle en `docs/RESULTADOS_ETAPA3.md`.
- El registro tiene 18 variantes. Claude corrió la validación en su entorno y copió `registro.db`, que conserva el experimento #1 de Kaiser.
- Falta que ChatGPT revise el veredicto (tarea 14).

## 2026-12-24: etapa 2 cerrada

- ChatGPT aprobó la tarea 11. La etapa 2 queda cerrada: motor con costos y riesgo, registro, réplica independiente y auditoría.
- Se escribió la propuesta de las dos hipótesis de la etapa 3 en `docs/HIPOTESIS.md`. Falta que Kaiser la apruebe. No se ha probado ninguna.

## 2026-12-24: tercera auditoría

- ChatGPT dejó tres condiciones para aprobar la tarea 11, y las tres están cumplidas: el conteo de variantes, el rechazo de datos incompletos y la réplica de Gemini con las reglas vigentes.
- Gemini reescribió su réplica: coincide en 1.330 de 1.330 ejecuciones y en 10 de 10 casos límite.
- Falta que ChatGPT lo confirme.
- También se corrigieron los dos hallazgos de gravedad baja. `tests_motor.py` pasa a 49 pruebas.
- Los resultados de la primera corrida siguen iguales.

## 2026-12-24: segunda ronda de correcciones de la auditoría

- ChatGPT confirmó que los 8 errores anteriores quedaron resueltos y encontró 5 nuevos. Los 5 se reprodujeron y se corrigieron. `tests_motor.py` pasa a 46 pruebas.
- Corrección a lo escrito antes: vender todos los stops al mínimo de la vela **no** es el peor caso posible.
- El motor también rechaza ahora precios vacíos o no positivos y capital no positivo.
- Los resultados de la primera corrida siguen iguales, y la réplica de Gemini sigue coincidiendo.
- El experimento #1 se guardó antes de que existiera la huella de la señal. Por eso, al volver a correr `laboratorio.py`, el registro cuenta 2 variantes y no 1.

## 2026-12-24: instrucciones para las IA

- `AGENTS.md` decía que Codex escribe el código. Ahora lo limita a leer, probar y reportar.
- `CLAUDE.md` describe también la etapa 2, el examen final bajo llave y las reglas del registro.

## 2026-12-24: réplica de Gemini y correcciones de la auditoría

- Gemini repitió el cálculo sin ver el código: 1.330 de 1.330 ejecuciones iguales.
- ChatGPT encontró 8 errores y 2 sospechas en el código. Los 8 se reprodujeron y se corrigieron, cada uno con su prueba. `tests_motor.py` pasa de 28 a 38 pruebas.
- Los resultados de la primera corrida no cambian: ninguno de los errores llegó a ocurrir con esos datos.
- El detalle está en `auditorias/`. Falta que ChatGPT revise las correcciones.

## 2026-12-23: motor con costos, riesgo y registro (tareas 7, 8 y 9)

- Nuevos: `costos.py`, `riesgo.py`, `registro.py`, `laboratorio.py` y `tests_motor.py` (28 pruebas). `estrategia.py` se amplió; las funciones del Mes 1 no cambiaron.
- La ganancia se calcula por tres caminos y coincide.
- Primera corrida con datos reales, con la señal de ejemplo del Mes 1: BTC −10,56 % y ETH +2,02 %. La parada por caída de 15 % detuvo las dos cuentas en junio de 2020.
- Detalle encontrado en `generar_senales`: cuando la SMA20 no cambia, el redondeo puede hacerla parecer creciente. Pasa en 3 velas de ETH de 51.864. No se corrigió porque es la señal de ejemplo; las estrategias de la etapa 3 deben comparar `cierre > cierre de hace 20 velas`.
- Falta la réplica de Gemini (tarea 10) y la auditoría de ChatGPT (tarea 11).

## 2026-12-23: primera descarga real, etapa 1 cerrada

- 83 meses de BTC y 83 de ETH, todos verificados con su CHECKSUM.
- Datos de diseño: 51.833 velas por activo, de enero de 2020 a noviembre de 2025. Cero duplicados y cero velas imposibles.
- Faltan 31 horas por activo (0,06 %), en 15 tramos entre 2020 y 2023. Son exactamente las mismas en BTC y ETH, lo que apunta a paradas de Binance y no a errores de descarga.
- El año del examen final está completo: ningún hueco. No se miraron sus precios.

## 2026-12-23: protección de claves y descarga de datos

- `.gitignore` ahora excluye `.env` y la carpeta `datos/`.
- Nuevo módulo `descarga.py` con 15 pruebas propias en `tests_descarga.py`.
- Corregido el README: la velocidad supera la meta unas 10 veces, no 30 (hallazgo de ChatGPT).
- **Probado con archivos fabricados, no con los de Binance.** La primera descarga real la hace Kaiser.
