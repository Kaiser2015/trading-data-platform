# Reglas de la ronda 2: tendencia con unas 30 monedas

**Estado:** propuesta del 25 de diciembre de 2026. Falta la crítica de ChatGPT y la aprobación de Kaiser. **No se ha probado nada con estas reglas.**

Si algo de este archivo cambia después de ver un resultado, cuenta como una variante nueva.

## Qué se quiere saber

¿La misma regla de tendencia funciona mejor si el riesgo se reparte entre unas 30 monedas en lugar de dos?

La señal, el stop y el riesgo total son los de la ronda 1. Si funciona mejor, las 30 monedas serán la base del modelo de la ronda 3, que necesita muchos más ejemplos que las 73 señales de BTC y ETH.

## Qué monedas entran

| Regla | Valor |
| --- | --- |
| Candidatas | Todos los pares contra USDT del archivo público de Binance, más de 700, también los que ya retiró |
| Elección | El día 1 de cada mes a las 00:00 UTC entran las 30 con más volumen |
| Volumen | Mediana del volumen diario en USDT de los 30 días anteriores. Con la mediana, un solo día de locura no mete una moneda |
| Antigüedad | Al menos 60 días de velas antes de entrar |
| Excluidas | Los 83 pares del anexo: monedas atadas al dólar, a otra divisa o al oro, productos apalancados y copias de otra moneda. Desde junio de 2026, también las acciones que Binance vende como fichas |
| Estables no previstas | Fuera si su cambio diario mediano, sin signo, es menor que 0,2 % en los 30 días anteriores |
| Interrupciones | Si pasa más de 3 días sin velas, o si el precio se multiplica por más de 5 de una vela a la siguiente, lo que sigue se trata como otra moneda. LUNA, por ejemplo, volvió con el mismo nombre después de colapsar en mayo de 2022 |

Si en algún mes hay menos de 30 que cumplan, se usan las que haya.

## Cuándo compra y cuándo vende

| Regla | Valor |
| --- | --- |
| Señal | La de la ronda 1: se enciende al superar el máximo de las 480 velas anteriores y se apaga al perder el mínimo de las 240 anteriores |
| Historia | La señal se calcula con todas las velas de la moneda, también las de antes de entrar en la lista |
| Comprar | Solo cuando la señal pasa de apagada a encendida y la moneda está en la lista del mes de esa vela. Una señal que ya venía encendida no cuenta, tampoco al empezar una cuenta |
| Vender | Cuando la señal se apaga o el precio toca el stop |
| Stop | 2 ATR diarios, igual que en la ronda 1 |
| Salir de la lista | No obliga a vender. La posición sigue hasta que la señal se apague o salte el stop. Por eso puede haber algo más de 30 posiciones a la vez |
| Moneda retirada o interrumpida | Se vende al mínimo de su última vela con operaciones |
| Ejecución | Igual que en la ronda 1: en la apertura de la vela siguiente, y nunca en una hora sin operaciones |

## Dinero y costos

| Regla | Valor |
| --- | --- |
| Cuenta | Una sola, de 20.000 USDT simulados, para todas las monedas |
| Riesgo total | 1 % del capital, el mismo de la ronda 1 |
| Riesgo por operación | 1 % dividido entre 30, es decir, 0,033 % |
| Compras simultáneas | Todas usan el capital al cierre de la vela anterior, así que el orden no importa |
| Parada | Si la cuenta cae 15 % desde su máximo, vende todo y no opera más |
| Comisión | 0,10 % por ejecución |
| Deslizamiento | 0,05 % en BTC y ETH; 0,10 % en las demás |

**Por qué el riesgo total sigue en 1 %.** Las criptomonedas caen juntas. Entre BTC y ETH la correlación fue de 0,83; con ese nivel, tener 30 monedas a la vez reduce el riesgo solo como si fueran 1,2 independientes. Subir el riesgo total sería apostar más a lo mismo. El tamaño no cambia el Sharpe y se puede ajustar después.

## Cómo se decide

La comparación es la misma estrategia, con las mismas reglas y el mismo riesgo total, usando solo BTC y ETH (0,5 % cada una).

| Resultado | Qué pasa |
| --- | --- |
| Su Sharpe supera al de BTC y ETH, y aprueba la prueba 3 | Las 30 monedas quedan como base de la ronda 3 |
| Además aprueba las ocho pruebas | La base es sólida, pero el examen final sigue cerrado hasta tener el sistema completo |
| No supera a BTC y ETH, o no supera al azar | Se descarta por escrito. Las reglas de la ronda 3 dirán con qué monedas se entrena el modelo |

Una diferencia pequeña de Sharpe puede ser suerte. Por eso, quedarse como base no significa estar aprobada.

## Las ocho pruebas

| N.º | Prueba | Cómo se calcula | Aprueba si | Frente a la ronda 1 |
| --- | --- | --- | --- | --- |
| 1 | Costos | Costos por 1,5; todos los stops al mínimo de la vela; 1.000 mezclas al azar (semillas 0 a 999, probabilidad 0,5) | Gana en las dos primeras y en al menos 950 de las 1.000 mezclas | Igual |
| 2 | Datos nuevos | Sharpe de 2020 a 2022 contra Sharpe de 2023 a noviembre de 2025. Cuenta nueva en cada tramo; la señal conoce la historia anterior | Los dos son positivos y el segundo es al menos el 70 % del primero | Igual |
| 3 | Contra el azar | 1.000 versiones. Cada señal conserva su moneda y su duración, pero empieza en una hora al azar en que la moneda estaba en la lista, sin encimarse con otra de la misma moneda | Termina con más capital que al menos 950 | Se adapta a la lista mensual |
| 4 | Contra comprar y mantener | Una parte fija se invierte en comprar y mantener y el resto queda en efectivo, con ajuste mensual y costos. La parte se elige para que su caída máxima sea igual a la de la estrategia | Gana más que dos rivales: mitad BTC y mitad ETH, y las monedas de la lista por partes iguales | **Cambia** |
| 5 | Intervalo de confianza | 10.000 remuestreos de los meses completos de la cuenta (semilla 0) | El límite inferior del 95 % de la ganancia mensual media es mayor que cero | **Cambia** |
| 6 | Corrección por intentos | Deflated Sharpe con todas las variantes del registro. La varianza entre intentos es la del puro azar: 1 / (días − 1) | Es al menos 0,95 | **Cambia** |
| 7 | Sensibilidad | 20 % arriba y 20 % abajo, de a uno: las 480 velas, las 240 velas, el stop y el número de monedas (24 y 36) | Gana en las ocho variantes | Se agrega el número de monedas |
| 8 | Tipo de mercado | Cada mes es de subida (más de +5 %), de caída (menos de −5 %) o lateral, según el promedio de las monedas de la lista | No se activa la parada, y en ningún tipo pierde más de 15 % en total | La parada mira la cuenta única |

**Intentos.** El registro tiene 17 variantes y esta ronda suma 10: la principal, la comparación y las ocho de sensibilidad. Con 27 intentos y casi seis años, la prueba 6 exige un Sharpe anual de entre 1,5 y 1,6.

## Por qué cambian tres pruebas

- **La 4** comparaba una estrategia que invierte una parte pequeña con otra que lo invierte todo. Ahora las dos arriesgan lo mismo.
- **La 5** trataba como independientes operaciones que ganan con el mismo movimiento (hallazgo H14-03 de ChatGPT). Sortear meses completos las mantiene juntas.
- **La 6** medía la varianza entre ideas muy distintas, y el resultado dependía de cuáles se hubieran mezclado. Ahora usa la que tendrían estrategias sin ninguna ventaja, y sigue contando todos los intentos.

**En conjunto son más fáciles que las de la ronda 1, y hay que decirlo.** Con ellas, la tendencia de la ronda 1 habría aprobado la 4 y la 5, y habría fallado la 6 con 0,84 en lugar de 0,40. La 8 también se vuelve más fácil: la suma de sus dos cuentas cayó como máximo 10,6 %, sin llegar a la parada.

No se aplican hacia atrás: tendencia y FVG siguen descartadas. ChatGPT debe decir si los cambios son razonables o si Claude se está poniendo la tarea más fácil.

## Datos

- **Diseño:** de enero de 2020 a noviembre de 2025. Las velas de octubre a diciembre de 2019 solo dan historia; no se opera en ellas.
- **Examen final:** no se descarga ningún mes desde diciembre de 2025 de ninguna moneda nueva.
- Cada archivo se verifica con su CHECKSUM. Las horas sin velas se completan con precio plano y volumen cero, como en la ronda 1.

## Qué se espera

Lo más probable es tener más operaciones y un resultado más estable que con dos monedas, y aun así fallar la prueba 6. También puede salir peor: muchas monedas pequeñas pasaron años cayendo.

## Puntos débiles

- **No es una prueba independiente.** BTC y ETH ya se vieron en este mismo período, y las demás se mueven con ellas. La evidencia independiente es el examen final.
- **Las compras son muy pequeñas,** de decenas de USDT. En la simulación no importa, pero con una cuenta real pequeña Binance podría rechazarlas. Se resuelve en la etapa 4.
- **El deslizamiento de 0,10 % es un supuesto.** La prueba 1 lo sube a 0,15 %.

## Decisiones de Claude que conviene discutir

Ninguna sale de un resultado. Son las que más podrían cambiarlo:

1. Medir el volumen con la mediana de 30 días y pedir 60 días de antigüedad.
2. Ignorar las señales que ya venían encendidas al entrar en la lista.
3. Conservar la posición cuando la moneda sale de la lista.
4. Mantener el riesgo total en 1 %.
5. Pasar de dos cuentas separadas a una sola.
6. Sortear meses completos en la prueba 5, y no bloques de otro tamaño.

## Orden de trabajo

1. ChatGPT critica estas reglas, sin descargar ni probar nada.
2. Claude responde cada objeción y corrige lo que haga falta.
3. Kaiser aprueba y sube la versión final a GitHub. Esa fecha demuestra que las reglas son anteriores a los resultados.
4. Claude programa la descarga y el motor de una sola cuenta, con sus pruebas.
5. Kaiser corre la descarga en su computador.
6. ChatGPT audita el motor antes de que nadie vea un resultado.
7. Claude corre las ocho pruebas una sola vez y escribe el veredicto.

## Anexo: pares excluidos

Lista hecha el 25 de diciembre de 2026 con los nombres del archivo de Binance, sin mirar precios.

**Atados al dólar, a otra divisa o al oro (29):** AEUR, AUD, BFUSD, BKRW, BUSD, DAI, EUR, EURI, FDUSD, GBP, KGST, PAX, PAXG, RLUSD, RWUSD, SUSD, TUSD, U, USD1, USDC, USDE, USDP, USDS, USDSB, USDSOLD, UST, USTC, XAUT, XUSD.

**Productos apalancados (50):** las versiones UP y DOWN de 1INCH, AAVE, ADA, BCH, BNB, BTC, DOT, EOS, ETH, FIL, LINK, LTC, SUSHI, SXP, TRX, UNI, XLM, XRP, XTZ y YFI; las versiones BULL y BEAR de BNB, EOS, ETH y XRP; y BULL y BEAR. JUP y SYRUP no son apalancados y sí pueden entrar.

**Copias de otra moneda (4):** BETH, BNSOL, WBETH, WBTC.
