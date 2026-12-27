# ChatGPT, cuarta auditoría del motor de la ronda 2 (27 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b3117dc17c08191821b3b1784de99f2>. Revisó la versión `809f1be`, sin correr la estrategia con datos reales. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobado.** Ningún hallazgo es de gravedad alta. Da por resueltos los seis puntos de la tercera auditoría. Comparó una por una las reglas aprobadas con el código, y reconstruyó por su cuenta las listas y los datos de los 711 pares: no encontró diferencias. Quedan cuatro hallazgos medianos y nueve observaciones menores.

Claude repitió los ejemplos y obtuvo las mismas cifras. **Los trece tienen razón, y los trece están corregidos.**

## Los cuatro medianos

| N.º | Hallazgo | Comprobación | Respuesta |
| --- | --- | --- | --- |
| R4-01 | La corrida única se podía saltar | Se repite: dos corridas a la vez calculaban las dos, y tras un fallo al guardar se podía repetir | **Corregido.** La corrida se reserva antes de calcular, y todo lo que se ve queda escrito |
| R4-02 | Cambiar un mínimo de BTC en las velas de la ronda 1 movía la prueba 6b | Se repite: cambian 15 de 17 variantes, y el umbral pasa de 1,29826 a 1,23957 | **Corregido.** La huella de esas velas está fijada, y se revisa antes de armar el mercado |
| R4-03 | Un Sharpe indefinido valía cero sin avisar | Se repite: 3.494 remuestreos, con el intervalo entre 0,87434 y 1,61352 | **Corregido** con una regla que Kaiser aprobó hoy, antes de ver cualquier resultado |
| R4-04 | Cambiar una regla después de un resultado no sumaba otra variante | Se repite: 45 filas y 27 variantes | **Corregido.** Ahora son 28 |

### R4-01: una sola corrida

Antes de calcular nada, el programa crea `resultados/ronda2.txt` en modo exclusivo: el sistema operativo solo deja que uno lo cree.

- **Dos a la vez.** Una calcula y la otra se detiene. Se prueba con dos hilos que llegan juntos a la carga de datos, como en el ejemplo de ChatGPT, y con otra corrida que empieza justo después de comprobar que no había ninguna. Aparte, se lanzaron seis programas a la vez, en seis rondas: siempre calculó uno solo.
- **Se corta después de ver algo.** Cada línea se escribe antes de mostrarse. Si la corrida falla o se interrumpe, el archivo dice qué se vio y por qué se detuvo, y le falta la línea «La corrida terminó».
- **Repetir.** El programa se niega si hay una corrida anterior, terminada o no. Repetirla exige `--repetir`, con el nombre de la última corrida y el motivo. Cada decisión autoriza una sola: la corrida nueva se llama `ronda2_2`, y nada de lo anterior se borra.
- **Archivos borrados.** Si faltan los archivos pero `registro.db` tiene experimentos de esta ronda, también se niega.

Si los datos no cargan, la corrida no se gasta, porque todavía no se vio nada.

### R4-02: las velas de la ronda 1

`cargar_datos` exige que tengan la huella `9bb021ea2bd8`, la misma de los experimentos de la ronda 1 en `registro.db`. Cubre las fechas, los precios, el volumen, el número de operaciones y el delta. Una prueba cambia cada columna de una sola vela, sin tocar ningún cierre en el caso del mínimo, y comprueba que la validación se detiene antes de armar el mercado.

### R4-03: una cuenta que no se mueve

La regla está escrita y aprobada al final de `docs/HIPOTESIS_RONDA2.md`:

1. Una cuenta sin un solo cambio en todo el período tiene Sharpe 0.
2. El intervalo de la diferencia se calcula con todos los remuestreos y también sin los que tengan una cuenta quieta. Vale el límite inferior más bajo.
3. Si la cuenta se movió y su desviación es cero, su Sharpe no existe: queda indefinido y la validación se detiene. También si la desviación es tan pequeña que solo puede ser redondeo. Antes, una cuenta que ganaba 0,1 % exacto cada día daba un número enorme.

En el ejemplo de los 71 meses, el intervalo con todos los remuestreos es [0,87434, 1,61352], y sin los 3.494 quietos, [1,27619, 1,63922]. Decide 0,87434. Si la cuenta quieta hubiera ganado en lugar de perder, decidiría el otro. En el ejemplo de los tres días, donde B está quieta en todos, el resultado pasa de *mejora demostrada* a *mejora sin demostrar*.

`validacion.sharpe_diario`, de la ronda 1, no cambió. La ronda 2 ya no usa su cociente, solo los rendimientos diarios que calcula.

El caso existe, pero es raro. En los 200 mercados del ensayo solo apareció una vez: en el mercado 1159, un remuestreo de los 10.000 tuvo una cuenta quieta. La decisión no cambió.

### R4-04: cambiar una regla después de un resultado

La validación cuenta con cuántas versiones distintas se han corrido las ocho pruebas, y cada una después de la primera suma una variante a la prueba 6a. Una versión es distinta si cambian las listas de monedas o cualquiera de los 15 archivos del proyecto que usa la validación.

No separa las correcciones técnicas de los cambios de reglas: cuentan las dos. Así nadie tiene que decidir, después de ver un resultado, de qué tipo fue un cambio.

En la 6b no se suma nada si solo cambió un límite, porque los rendimientos son los mismos. Si cambia lo que se compra, por la señal o por las listas, el registro ve más de 27 variantes y la validación se detiene, como antes.

### Dos huecos parecidos que encontró Claude al revisar esto

- **El código de la ronda 1 no contaba.** La huella dejaba fuera ocho de los 15 archivos que usa la validación, entre ellos `costos.py` y `estrategia.py`. En una copia, cambiar la comisión en `costos.py` movía el umbral de la prueba 6b y seguían siendo 27 variantes. Es el mismo caso de R4-02, con código en lugar de datos. Ahora la huella cubre todo lo que se usa, y una prueba lo compara con los archivos que Python abre de verdad. La del ensayo, igual.
- **Con un `registro.db` vacío la validación corría igual,** y también salían 27 variantes. No se habría notado otra idea ya probada, ni una corrida anterior con sus archivos borrados. Ahora no empieza si faltan las 17 variantes de la ronda 1.

## Las nueve menores

| N.º | Observación | Respuesta |
| --- | --- | --- |
| B07 | Una primera fila con la hora mal escrita se tomaba por encabezado | **Corregido.** Solo se salta una fila que diga `open_time`. Cualquier otra hora que no sean cifras detiene la descarga |
| B08 | 1,0000000000000001 operaciones pasaban por 1 | **Corregido.** Se revisa el texto antes de convertirlo |
| B09 | `separar_monedas` aceptaba operaciones negativas o ausentes | **Corregido.** También rechaza otros valores vacíos, y horas repetidas o en desorden |
| B10 | Un fallo al preparar el informe dejaba autorizados los datos | **Corregido.** `origen.json` se escribe de último |
| B11 | Un empate exacto podía contar como ganancia | **Corregido.** Una ganancia cuenta si pasa de 0,00002 USDT. Un Sharpe o un porcentaje, si pasa de 0,000000001 |
| B12 | La agitación no es exactamente una varianza | **Escrito.** La medida no cambia, porque el ensayo se hizo con ella. El programa y `docs/DETALLES_RONDA2.md` ahora dicen qué mide |
| B13 | El ensayo podía reanudar con semillas repetidas | **Corregido.** Compara cada fila con la semilla que toca. Si no coinciden, empieza de nuevo. Además, si se corta justo al guardar, ya no se daña lo anterior |
| B14 | Una prueba suponía que invertir más siempre gana más | **Corregido.** La prueba mira los dos vecinos de la proporción elegida. Se agregó el ejemplo del 25 % |
| B15 | ERD está entre los 36 puestos guardados y no opera al empezar el mes | **Escrito.** `docs/DETALLES_RONDA2.md` ya distingue la lista de 30 de los 36 puestos |

También quedó escrito que las 1.000 semillas de la prueba 3 dan 990 corrimientos distintos.

Cada corrección del código tiene al menos una prueba que falla con la versión anterior. `tests_ronda2.py` pasa de 102 a 111.

## Los datos y los ensayos

Kaiser repitió la descarga con el código corregido (versión `93bb81a1be93`). Son los mismos 711 pares, y los ocho archivos son idénticos a los que ya estaban revisados.

**Los ensayos.** Se corrieron otra vez los 1.200 mercados inventados con el código corregido. Los tres archivos de `resultados/` tienen la huella de esta versión, `ensayar@6a11409f55ae+08fa508dcc7c`. Todas las cifras que ya se guardaban son iguales, mercado por mercado: 0 de 200 aprueban las ocho pruebas, y la prueba 3 deja pasar 29 de 1.000 sin ventaja y reconoce 164 de 200 con ventaja.

**El programa completo.** También se corrió de principio a fin tres veces, con las monedas, fechas y volúmenes de la descarga y precios inventados. Terminó bien, y la segunda vez se negó a repetir. No dice nada del resultado real.

**Errores plantados.** Ahora son 253, uno a la vez. Al principio cuatro de los nuevos pasaban sin que nadie los notara. El más importante cambiaba el límite inferior con que se decide si hay una *mejora demostrada*. Se agregaron comprobaciones, y las pruebas los detectan todos.

## Qué revisar en la próxima auditoría

Las cuatro condiciones de cierre, las nueve observaciones y lo que cambió desde `809f1be`: `monedas.py`, `descarga_ronda2.py`, `validacion_ronda2.py`, `ensayo_ronda2.py`, `tests_ronda2.py` y la aclaración al final de `docs/HIPOTESIS_RONDA2.md`. El motor de la cuenta, el rival y los límites no cambiaron.
