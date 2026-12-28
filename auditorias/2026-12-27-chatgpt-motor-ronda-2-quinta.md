# ChatGPT, quinta auditoría del motor de la ronda 2 (27 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b319a7d538481918df808046ba8f233>. Revisó la versión `050a67e`, sin correr la estrategia con datos reales. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobado.** Ningún hallazgo es de gravedad alta. Da por resueltos los trece puntos de la cuarta auditoría y los dos huecos que encontró Claude. No encontró errores en las compras, las ventas, los costos ni la contabilidad, ni nada que afecte la primera corrida con los datos actuales. Quedan dos hallazgos medianos, sobre lo que pasaría al repetir la corrida, y nueve observaciones menores.

Claude repitió los once ejemplos y obtuvo las mismas cifras. **Los once tienen razón.** Los dos medianos y siete menores están corregidos. Los otros dos menores quedan anotados para la próxima descarga.

## Los dos medianos: ya no se puede repetir

| N.º | Hallazgo | Comprobación |
| --- | --- | --- |
| R5-01 | Si después de una corrida cambia lo que compra el motor, la prueba 6b olvida los rendimientos anteriores | Se repite en `_pequeno(2)`: las operaciones pasan de 56 a 31 y nadie se detiene. El límite da 1,878322, y con las diez series anteriores da 1,898853 |
| R5-02 | Una autorización para repetir servía otra vez si se perdían los archivos de la repetición | Se repite: tres corridas terminadas con una sola decisión |

Los dos venían de lo mismo: el programa dejaba repetir la corrida, y cada forma de hacerlo abría un hueco. En lugar de tapar cada uno, **se quitó la opción**. Ahora la corrida única es un programa aparte, `correr_ronda2.py`:

1. Aparta `registro.db` con un bloqueo de SQLite. Dos corridas no pueden calcular a la vez. Si el programa se corta, el sistema suelta el bloqueo solo.
2. Hace las cuentas en una copia temporal del registro, y en la pantalla solo dice por cuál prueba va.
3. Guarda juntos el resultado completo y sus experimentos en `registro.db`, en una sola operación: entra todo o no entra nada.
4. Después escribe los archivos y muestra el resultado.

De ahí salen las dos condiciones de cierre:

- **R5-01.** `validar()` se niega si el registro ya tiene experimentos de esta ronda, antes de calcular nada. Da igual si cambió el motor, un límite, las listas o el resto del código. Una prueba lo comprueba con cada cambio, y pone un motor que falla si alguien lo llama: no llega a correr. Así tampoco hace falta distinguir un cambio de límite de un cambio de compras, porque ninguno de los dos corre.
- **R5-02.** Ya no hay autorizaciones. Cada corrida que empieza queda en una tabla propia del registro, `corridas`, con su fecha y la versión del código. La que termina guarda ahí también sus cuatro archivos. Si se pierden los archivos, el programa se niega igual y los vuelve a escribir. Si alguien pone un registro viejo en su lugar, basta con que quede un archivo para que se niegue.

Una corrida que se corta antes de guardar se puede volver a hacer, porque nadie vio un resultado. Tampoco pasa en silencio: queda anotada en el registro, y el informe de la que termine dice cuántas se cortaron y con qué versión. Con eso siguen cerradas las dos condiciones de R4-01.

**Hasta dónde protege.** Evita descuidos. No puede impedir que alguien cambie el programa, use otro registro u otra copia de la carpeta, borre a la vez los resultados y el registro, o abra la copia temporal de una corrida cortada. Está escrito en `docs/DETALLES_RONDA2.md`.

**Si algún día hace falta otra validación,** será otra decisión de Kaiser y otro programa, con su auditoría. Tendrá que contar una variante más en la 6a y sumar a la 6b los rendimientos de esta. Por eso el resultado guarda también los rendimientos diarios de las 27 variantes.

## Las nueve menores

| N.º | Observación | Respuesta |
| --- | --- | --- |
| B16 | Con 17 variantes, pero una ajena, la corrida se gastaba antes de notarlo | **Corregido.** Se detiene igual, pero no gasta nada: no se guardó ni se vio ningún resultado |
| B17 | Bastaba escribir `--c` para correrla | **Corregido.** Solo acepta la opción completa |
| B18 | El motivo de una repetición podía hacerla parecer terminada | **Ya no existe.** No hay motivos ni archivo de estado |
| B19 | Un residuo de redondeo daba un Sharpe anual de 11 | **Corregido.** Un rendimiento diario de hasta 0,000000001 cuenta como cero antes de dividir. Lo indefinido sigue indefinido |
| B20 | El límite para declarar indefinido un Sharpe puede dejar fuera variaciones reales | **Escrito.** El programa y `docs/DETALLES_RONDA2.md` dicen que es un margen escogido. No cambió |
| B21 | El cálculo rápido del ensayo conservaba el tratamiento anterior | **Corregido.** Usa la misma función que la validación |
| B22 | Un encabezado parcialmente falso o un carácter nulo pasan la lectura | **Para la próxima descarga** |
| B23 | `separar_monedas` pierde una vela que no está en la hora exacta | **Para la próxima descarga** |
| B24 | El ensayo podía conservar filas de más al reanudar | **Corregido.** El archivo queda solo con los mercados que se pidieron |

**Por qué B22 y B23 esperan.** Están en `descarga_ronda2.py` y `monedas.py`. Cambiarlos obligaría a Kaiser a repetir la descarga, y los ocho archivos actuales ya están revisados, con su huella fijada. Están anotados en `docs/DETALLES_RONDA2.md`, para hacerlos antes de bajar algo más. Esos dos programas no cambiaron, así que la descarga actual sigue sirviendo.

Se comprobó que los datos actuales no tienen el problema:

- **Primera vela saltada (B22).** Entre los 10.819 comienzos de mes de las 227 monedas, solo cinco no tienen operaciones a las 00:00. En IOTX y TFUEL, Binance publicó esa hora con cero operaciones. COCOS.2, ERD y SRM ya se habían retirado días antes. No falta ninguna vela.
- **Vela fuera de hora (B23).** Antes de separar las monedas, la descarga pasa todas las velas de los 711 pares por `revisar_velas`, y se detiene si una no está en su hora exacta. La de Kaiser terminó sin encontrar ninguna.
- **Carácter nulo (B22).** Solo se vería en los archivos originales. Cada uno coincide con la suma de control que publica Binance.

Un detalle del informe: en la tabla 9.1 están intercambiados los nombres `diario_operaciones.parquet` y `diario_volumen.parquet`. Las ocho huellas son correctas.

## Cómo se comprobó

`tests_ronda2.py` pasa de 111 a 113 pruebas. Se quitaron las cinco de la forma anterior de repetir, y entraron siete.

**Cortes de verdad.** `correr_ronda2.py` se corrió 600 veces con cuentas de mentira y procesos reales, y cada vez se mató en un momento al azar. En 573 no había terminado. Siempre quedó guardado todo o nada, y nunca se vio un resultado sin guardar. También se lanzaron seis copias a la vez, en seis rondas: siempre calculó una sola.

**Los ensayos.** Se corrieron otra vez los 1.200 mercados inventados. Los tres archivos de `resultados/` tienen la huella de esta versión, `ensayar@bdfb91baed45+08fa508dcc7c`. No cambió ninguna cifra, mercado por mercado: 0 de 200 aprueban las ocho pruebas, y la prueba 3 deja pasar 29 de 1.000 sin ventaja y reconoce 164 de 200 con ventaja.

**El programa completo.** `correr_ronda2.py` se corrió tres veces de principio a fin, con las monedas, fechas y volúmenes de la descarga y tres historias de precios inventados. Terminó bien las tres, y después se negó a repetir: con todo en su sitio, sin los archivos y con un registro viejo. No dice nada del resultado real.

**Errores plantados.** Ahora son 281, uno a la vez, y las pruebas los detectan todos. Los 54 nuevos deshacen o alteran estas correcciones. Uno pasó al principio sin que nadie lo notara, porque guardaba en dos pasos lo que debe entrar junto. Se agregó la prueba que faltaba. Se quitaron 26 errores de la parte del programa que ya no existe.

## Qué revisar en la próxima auditoría

Las dos condiciones de cierre, las siete observaciones corregidas y lo que cambió desde `050a67e`: `correr_ronda2.py` (nuevo), `validacion_ronda2.py`, `ensayo_ronda2.py` y `tests_ronda2.py`. El motor de la cuenta, la descarga, el rival, las reglas y los límites no cambiaron.
