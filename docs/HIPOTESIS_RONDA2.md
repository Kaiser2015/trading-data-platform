# Reglas de la ronda 2: tendencia con unas 30 monedas

**Estado:** aprobada por Kaiser el 25 de diciembre de 2026, antes de probar nada. Es la segunda versión, corregida tras la crítica de ChatGPT (`auditorias/2026-12-25-chatgpt-reglas-ronda-2.md`).

**Cambio aprobado por Kaiser el 26 de diciembre de 2026, también antes de probar nada:** el límite de la prueba 3 pasa de 950 a 995. Está al final de este archivo.

**Aclaración aprobada por Kaiser el 27 de diciembre de 2026, también antes de probar nada:** cuánto vale el Sharpe de una cuenta que no se mueve. Está al final de este archivo. El resto del texto es el del 25 de diciembre.

Si algo de este archivo cambia después de ver un resultado, cuenta como una variante nueva. Cuando una regla obliga a suponer algo, se supone en contra de la estrategia.

## Qué se quiere saber

¿La misma regla de tendencia funciona mejor si el riesgo se reparte entre unas 30 monedas en lugar de dos?

La señal, el stop y el riesgo total son los de la ronda 1. Si funciona mejor, las 30 monedas serán la base del modelo de la ronda 3, que necesita muchos más ejemplos que las 73 señales de BTC y ETH.

## Qué monedas entran

| Regla | Valor |
| --- | --- |
| Candidatas | Todos los pares contra USDT del archivo público de Binance, más de 700, también los que ya retiró |
| Elección | El día 1 de cada mes a las 00:00 UTC entran las 30 con más volumen, solo con datos hasta las 23:59:59 UTC del día anterior |
| Volumen | Mediana del volumen diario en USDT de los 30 días anteriores. Con la mediana, un solo día de locura no mete una moneda |
| Antigüedad | Al menos 60 días desde su primera vela, y operaciones el último día antes de la elección |
| Excluidas | Los 83 pares del anexo: monedas atadas al dólar, a otra divisa o al oro, productos apalancados y copias de otra moneda. Cada una se excluye por lo que es desde su primer día, no por lo que hizo su precio. Desde junio de 2026, también las acciones que Binance vende como fichas |
| Estables no previstas | Fuera si su cambio diario mediano, sin signo, es menor que 0,2 % en los 30 días anteriores |
| Mismo nombre, otra moneda | Si pasan 72 horas seguidas sin operaciones, o si el precio se multiplica por más de 5 de una vela a la siguiente, lo que sigue se trata como otra moneda y vuelve a contar sus 60 días. LUNA, por ejemplo, volvió con el mismo nombre después de colapsar en mayo de 2022 |

Si en algún mes hay menos de 30 que cumplan, se usan las que haya.

## Cuándo compra y cuándo vende

| Regla | Valor |
| --- | --- |
| Señal | La de la ronda 1: se enciende al superar el máximo de las 480 velas anteriores y se apaga al perder el mínimo de las 240 anteriores |
| Historia | La señal se calcula con todas las velas de la moneda, también las de antes de entrar en la lista |
| Comprar | Solo cuando la señal pasa de apagada a encendida y la moneda está en la lista del mes de esa vela. Una señal que ya venía encendida no cuenta, tampoco al empezar una cuenta |
| Vender | Cuando la señal se apaga o el precio toca el stop |
| Stop | 2 ATR diarios, igual que en la ronda 1 |
| Salir de la lista | No obliga a vender. La posición sigue hasta que la señal se apague o salte el stop, y sigue ocupando su parte del riesgo |
| Moneda que deja de operar | Durante 72 horas la posición sigue abierta, al último precio, y no se puede vender. Al cumplirse, se da por perdida y vale cero. También vale cero si el precio se multiplica por más de 5 de golpe |
| Ejecución | Igual que en la ronda 1: en la apertura de la vela siguiente, y nunca en una hora sin operaciones |

## Dinero y costos

| Regla | Valor |
| --- | --- |
| Cuenta | Una sola, de 20.000 USDT simulados, para todas las monedas |
| Riesgo total | Como máximo 1 % del capital, el mismo de la ronda 1 |
| Riesgo por operación | 1 % dividido entre el número de monedas de cada variante. Con 30, es 0,033 %. Incluye comisión y deslizamiento |
| Tope | Antes de comprar se suma lo que planeaba arriesgar cada posición abierta, también las de monedas que ya salieron de la lista. Una compra nunca hace pasar esa suma de 1 % del capital. Si no queda espacio, la señal se pierde |
| Compras simultáneas | Primero se vende y después se compra. Todas usan el capital al cierre de la vela anterior. Si no alcanza el riesgo o el efectivo, se reducen todas en la misma proporción |
| Parada | Si la cuenta cae 15 % desde su máximo, vende todo y no opera más |
| Comisión | 0,10 % por ejecución |
| Deslizamiento | 0,05 % en BTC y ETH; 0,10 % en las demás |

**Por qué el riesgo total sigue en 1 %.** Las criptomonedas caen juntas. Entre BTC y ETH la correlación fue de 0,83; con ese nivel, tener 30 monedas a la vez reduce el riesgo solo como si fueran 1,2 independientes. Subir el riesgo total sería apostar más a lo mismo. El tamaño no cambia el Sharpe y se puede ajustar después.

## Cómo se decide

La comparación es la misma estrategia, con las mismas reglas y el mismo riesgo total, usando solo BTC y ETH (0,5 % cada una).

| Resultado | Qué pasa |
| --- | --- |
| **Mejora demostrada.** Sharpe positivo y mayor que el de BTC y ETH, aprueba las pruebas 1, 2, 3 y 8, y el intervalo del 95 % de la diferencia de Sharpe queda por encima de cero | La versión con 30 monedas reemplaza a la de BTC y ETH como base |
| **Mejora sin demostrar.** Sharpe positivo y mayor que el de BTC y ETH, y aprueba las pruebas 1, 3 y 8 | Las 30 se usan en la ronda 3 para entrenar y probar el modelo, sin darlas por buenas. El modelo deberá superar a las dos bases |
| **No mejora.** Cualquier otro caso | Se descarta por escrito. Las reglas de la ronda 3 dirán con qué monedas se entrena el modelo |

El intervalo de la diferencia sale de remuestrear las dos cuentas juntas, con los bloques de la prueba 5.

El nivel intermedio existe porque esa evidencia es difícil de conseguir: en una simulación con seis años de datos inventados, una mejora real de 0,4 en el Sharpe solo se demostró entre 22 y 38 veces de cada 100. Sirve para seguir investigando, no para aprobar nada. Para eso hacen falta las ocho pruebas, y aun así el examen final sigue cerrado hasta tener el sistema completo.

## Las ocho pruebas

| N.º | Prueba | Cómo se calcula | Aprueba si | Frente a la ronda 1 |
| --- | --- | --- | --- | --- |
| 1 | Costos | Costos por 1,5; todos los stops al mínimo de la vela; 1.000 mezclas al azar (semillas 0 a 999, probabilidad 0,5) | Gana en las dos primeras y en al menos 950 de las 1.000 mezclas | Igual |
| 2 | Datos nuevos | Sharpe de 2020 a 2022 contra Sharpe de 2023 a noviembre de 2025. Cuenta nueva en cada tramo; la señal conoce la historia anterior | Los dos son positivos y el segundo es al menos el 70 % del primero | Igual |
| 3 | Contra el azar | 1.000 versiones (semillas 0 a 999). Todo el calendario de señales se corre en el tiempo, como si fuera un círculo, entre 90 días y el total menos 90. Cada señal conserva su duración, y las que eran simultáneas siguen siéndolo. Cada una pasa a la moneda con su mismo puesto por volumen en la lista de la nueva fecha | Termina con más capital que al menos 950 | **Cambia: más exigente** |
| 4 | Contra comprar y mantener | Dos rivales: mitad BTC y mitad ETH, y las monedas de la lista por partes iguales. Cada uno invierte una proporción fija, de 0 a 100 % en pasos de 0,1 puntos, y deja el resto en efectivo, con ajuste mensual y costos. De cada rival se toma la proporción que más gana sin caer más que la estrategia | Gana más que los dos | **Cambia: más fácil** |
| 5 | Intervalo de confianza | 10.000 remuestreos (semilla 0) de bloques de seis meses seguidos, hasta completar los 71 meses. El calendario se trata como un círculo | El límite inferior del 95 % de la ganancia mensual media es mayor que cero | **Cambia: más exigente** |
| 6 | Corrección por intentos | **a)** Deflated Sharpe con las 27 variantes, donde la varianza entre intentos es la del puro azar: 1 / (días − 1). **b)** El mayor Sharpe que daría el azar entre las 27: sus rendimientos diarios, sin su media, se remuestrean juntos 10.000 veces con los bloques de la prueba 5 y se dividen entre su desviación original | **a)** es al menos 0,95 y, además, **b)** el Sharpe de la estrategia supera el percentil 95 | **Cambia: más fácil en a), con b) como control nuevo** |
| 7 | Sensibilidad | 20 % arriba y 20 % abajo, de a uno: las 480 velas, las 240 velas, el stop y el número de monedas (24 y 36, con su propio riesgo por operación) | Gana en las ocho variantes | Se agrega el número de monedas |
| 8 | Tipo de mercado | Cada mes es de subida (más de +5 %), de caída (menos de −5 %) o lateral, según el cambio promedio de las monedas elegidas el día 1 | No se activa la parada, y en ningún tipo pierde más de 3.000 USDT en total, el 15 % del capital inicial | **Más fácil: la parada mira la cuenta única** |

En la prueba 3, dos señales que caigan en la misma moneda cuentan como dos posiciones, y una señal que cruce el final del período se cierra ahí.

En la prueba 4, si una moneda deja de operar, el rival la conserva a su último precio. Eso lo favorece, y hace la prueba más difícil.

**Intentos.** El registro tiene 17 variantes y esta ronda suma 10: la principal, la comparación y las ocho de sensibilidad. Con 27 intentos y casi seis años, la prueba 6a exige un Sharpe anual de entre 1,5 y 1,6.

## Por qué cambian las pruebas

- **La 3** movía cada moneda por su lado. Con 30 monedas que caen juntas, acertar un solo movimiento general parecería 30 aciertos. En mercados inventados con correlación de 0,8, esa versión aprobaba 32 de cada 100 reglas sin ninguna ventaja. La nueva aprueba 6.
- **La 4** comparaba una estrategia que invierte una parte pequeña con otra que lo invierte todo. Ahora las dos arriesgan lo mismo.
- **La 5** trataba como independientes operaciones que ganan con el mismo movimiento (hallazgo H14-03 de ChatGPT). Los bloques son de seis meses porque una tendencia puede durar varios.
- **La 6** medía la varianza entre ideas muy distintas, y el resultado dependía de cuáles se hubieran mezclado. Ahora usa la que tendrían estrategias sin ninguna ventaja. El control b) no supone que los días sean independientes.

**La 4, la 6a y la 8 son más fáciles que en la ronda 1, y hay que decirlo.** Con estas reglas, la tendencia de la ronda 1 habría aprobado la 4 (+13.728 contra +9.659 del rival) y habría sacado 0,84 en la 6a, cuando antes sacó 0,40. La suma de sus dos cuentas cayó como máximo 10,6 %, sin llegar a la parada. Aun así habría fallado la 6: 0,84 no llega a 0,95, y su Sharpe de 1,19 no supera el 1,25 que daría el azar en b).

No se aplican hacia atrás: tendencia y FVG siguen descartadas.

## Datos

- **Diseño:** de enero de 2020 a noviembre de 2025. Las velas de octubre a diciembre de 2019 solo dan historia; no se opera en ellas.
- **Examen final:** no se descarga ningún mes desde diciembre de 2025 de ninguna moneda nueva.
- Cada archivo se verifica con su CHECKSUM. Las horas sin velas se completan con precio plano y volumen cero, como en la ronda 1.

## Qué se espera

Lo más probable es tener más operaciones y un resultado más estable que con dos monedas, y aun así fallar la prueba 6. También puede salir peor: muchas monedas pequeñas pasaron años cayendo.

## Puntos débiles

- **No es una prueba independiente.** BTC y ETH ya se vieron en este mismo período, y las demás se mueven con ellas. Además, las ocho pruebas miran la misma historia: aprobarlas no son ocho evidencias distintas. La evidencia independiente es el examen final.
- **Una cuenta única puede evitar una parada** que sí habría ocurrido en una cuenta separada, como la de BTC en la ronda 1. Es razonable porque ahora se administra un conjunto.
- **Dar por perdida una moneda que deja de operar es más duro que la realidad** cuando solo cambia de nombre o cuando Binance avisa antes de retirarla.
- **Las compras son muy pequeñas,** de decenas de USDT. En la simulación no importa, pero con una cuenta real pequeña Binance podría rechazarlas. Se resuelve en la etapa 4.
- **El deslizamiento de 0,10 % es un supuesto.** La prueba 1 lo sube a 0,15 %.

## Decisiones que no tienen una única respuesta

Ninguna sale de un resultado. Son las que más podrían cambiarlo:

1. Medir el volumen con la mediana de 30 días y pedir 60 días de antigüedad.
2. Ignorar las señales que ya venían encendidas al entrar en la lista.
3. Conservar la posición cuando la moneda sale de la lista.
4. Mantener el riesgo total en 1 %.
5. Pasar de dos cuentas separadas a una sola.
6. Usar bloques de seis meses en las pruebas 5 y 6. Lo propuso ChatGPT.

## Orden de trabajo

1. Kaiser aprueba y sube esta versión a GitHub. Esa fecha demuestra que las reglas son anteriores a los resultados.
2. Claude programa la descarga y el motor de una sola cuenta, con sus pruebas.
3. Claude ensaya las ocho pruebas en 200 mercados inventados donde ninguna regla puede ganar. Si aprueban más de 10, se corrigen antes de usar datos reales.
4. Kaiser corre la descarga en su computador.
5. ChatGPT audita el motor y estas reglas finales, antes de que nadie vea un resultado.
6. Claude corre las ocho pruebas una sola vez y escribe el veredicto.
7. ChatGPT intenta tumbarlo.

## Anexo: pares excluidos

Lista hecha el 25 de diciembre de 2026 con los nombres del archivo de Binance, sin mirar precios.

**Atados al dólar, a otra divisa o al oro (29):** AEUR, AUD, BFUSD, BKRW, BUSD, DAI, EUR, EURI, FDUSD, GBP, KGST, PAX, PAXG, RLUSD, RWUSD, SUSD, TUSD, U, USD1, USDC, USDE, USDP, USDS, USDSB, USDSOLD, UST, USTC, XAUT, XUSD.

**Productos apalancados (50):** las versiones UP y DOWN de 1INCH, AAVE, ADA, BCH, BNB, BTC, DOT, EOS, ETH, FIL, LINK, LTC, SUSHI, SXP, TRX, UNI, XLM, XRP, XTZ y YFI; las versiones BULL y BEAR de BNB, EOS, ETH y XRP; y BULL y BEAR. JUP y SYRUP no son apalancados y sí pueden entrar.

**Copias de otra moneda (4):** BETH, BNSOL, WBETH, WBTC.

## Cambio del 26 de diciembre de 2026: el límite de la prueba 3

**Estado:** aprobado por Kaiser el 26 de diciembre de 2026. Nadie había corrido la estrategia con las 30 monedas reales, así que no responde a ningún resultado.

**Qué cambia.** En la prueba 3, la estrategia debe terminar con más capital que al menos **995** de los 1.000 calendarios al azar, y no 950. El sorteo, las semillas y la comparación quedan igual. Ninguna otra regla cambia.

**Por qué.** Este archivo dice que la prueba 3 deja pasar 6 de cada 100 reglas sin ventaja. Esa cifra estaba mal: salió de una simulación demasiado sencilla. En el ensayo del 25 de diciembre, con épocas tranquilas y violentas, dejó pasar 27 de 200, el 13,5 %. ChatGPT confirmó el problema en su auditoría y recomendó este límite, u otra medida que no dependa de cuánto se mueve el precio.

Hay dos causas. Las señales que más duran son las de monedas que subieron mucho, y a un precio más alto la misma posición gana y pierde más dinero cada hora. Además, la tendencia suele comprar cuando el precio empieza a moverse más que en los días anteriores. Con el calendario corrido se pierden las dos cosas, y el azar gana y pierde menos de lo que debería.

**Cómo se escogió.** Se compararon cuatro opciones en 220 mercados inventados. En 160 ninguna regla tiene ventaja; en 60 las tendencias existen de verdad, y la estrategia tiene un Sharpe medio de 0,92.

| La estrategia debe superar | Aprueba sin ventaja | Aprueba con ventaja |
| --- | --- | --- |
| 950 calendarios, en ganancia (regla del 25 de diciembre) | 17 de 160 (11 %) | 55 de 60 (92 %) |
| **995 calendarios, en ganancia (regla nueva)** | **6 de 160 (4 %)** | **52 de 60 (87 %)** |
| 950 calendarios, en Sharpe | 2 de 160 (1 %) | 41 de 60 (68 %) |
| 900 calendarios, en Sharpe | 8 de 160 (5 %) | 54 de 60 (90 %) |

Con 995 la suerte pasa menos de 5 veces de cada 100, se pierde poca capacidad de reconocer una ventaja real, y cambia un solo número.

**Cómo se comprobó.** Con otros 1.200 mercados, que no se usaron para escoger. El criterio se fijó antes de correrlos: de 800 sin ventaja, como máximo 52 aprobados.

| Mercados nuevos | Superan a 950 (regla del 25 de diciembre) | Superan a 995 (regla nueva) |
| --- | --- | --- |
| 800 sin ventaja | 75 de 800 (9,4 %) | **23 de 800 (2,9 %)** |
| Los 200 sin ventaja del ensayo completo | 18 de 200 (9,0 %) | **6 de 200 (3,0 %)** |
| 200 con ventaja, con un Sharpe medio de 0,87 | 188 de 200 (94 %) | **164 de 200 (82 %)** |

Cumple el criterio: 23 aprobados de 800, con un máximo de 52. El cambio tiene un precio: reconoce 82 de cada 100 ventajas reales de ese tamaño, y con 950 reconocía 94.

**Por qué no 996.** En los mismos mercados nuevos da casi lo mismo: aprueban 27 de 1.000 sin ventaja en lugar de 29, y 161 de 200 con ventaja en lugar de 164. Se dejó 995 porque se fijó antes de correrlos.

**Qué no garantiza.** Superar a 995 de 1.000 no significa que la suerte lo consiga 5 de cada 1.000 veces: en los mercados inventados lo consigue unas 3 de cada 100. Eso depende de cuánto más se mueve el precio durante las señales que con el calendario corrido. Si en el mercado real la diferencia es mayor que en los inventados, la suerte pasará más veces. La validación mostrará esa diferencia junto al resultado de la prueba 3, solo como información.

## Aclaración del 27 de diciembre de 2026: una cuenta que no se mueve

**Estado:** aprobada por Kaiser el 27 de diciembre de 2026. Nadie había corrido la estrategia con las 30 monedas reales, así que no responde a ningún resultado.

**El caso.** El Sharpe es la ganancia media dividida entre la desviación. Si una cuenta pasa todo un período en efectivo, las dos son cero y esa división no existe. Puede ocurrir en el intervalo de la diferencia con BTC y ETH (en «Cómo se decide»): si una cuenta activa su parada, desde ahí no se mueve más, y en algunos remuestreos solo tocan meses quietos. Las reglas no decían qué hacer. El programa ponía cero sin avisar, y ChatGPT lo señaló en su cuarta auditoría (R4-03).

**La regla.**

1. Una cuenta que no se movió en todo el período tiene Sharpe 0: ni ganó ni arriesgó.
2. El intervalo de la diferencia se calcula dos veces: con todos los remuestreos, y sin los que tengan alguna cuenta quieta. Vale el límite inferior más bajo.
3. Si la cuenta sí se movió y su desviación es cero, su Sharpe no existe, y la validación se detiene.

**Por qué el más bajo.** Contar 0 ayuda a la estrategia cuando la otra cuenta ganó, y la perjudica cuando la otra perdió. Con el más bajo de los dos, este caso nunca la ayuda. Por lo mismo, si todos los remuestreos tienen una cuenta quieta, la mejora no se da por demostrada.

**Qué cambia.** Ningún límite. Solo puede hacer más difícil una *mejora demostrada*.
