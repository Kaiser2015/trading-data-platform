# Resultados de la etapa 3

**Veredicto: las dos estrategias se descartan.** Tendencia aprobó 5 de 8 pruebas y FVG ninguna. El examen final sigue cerrado. ChatGPT repitió la validación y ratificó el veredicto (`auditorias/2026-12-24-chatgpt-tarea-14.md`).

> **Corrección del 24 de diciembre de 2026.** La primera versión decía que tendencia aprobaba 4 pruebas y fallaba la 2. Era un error de Claude: el código borraba las velas anteriores a 2023, y la estrategia empezaba a operar tarde. Con la regla tal como se aprobó, la prueba 2 pasa. El veredicto no cambia, porque fallan otras tres.

Reglas y límites: `HIPOTESIS.md`, aprobado antes de correr. Datos de diseño, de enero de 2020 a noviembre de 2025, con dos cuentas simuladas de 10.000 USDT. Para repetirlo: `python validacion.py`.

| N.º | Prueba | Tendencia | FVG |
| --- | --- | --- | --- |
| 1 | Costos | **Aprueba.** +13.230 con costos por 1,5; +13.185 con stops al mínimo; ganan 1.000 de 1.000 mezclas | Falla. −2.243, −2.203 y 0 de 1.000 |
| 2 | Datos nuevos | **Aprueba.** Sharpe de 1,45 a 1,33: conserva el 92 % y se exigía el 70 % | Falla. −0,25 y −0,34 |
| 3 | Contra el azar | **Aprueba.** Supera a 1.000 de 1.000 | Falla. Supera a 561 de 1.000 |
| 4 | Contra comprar y mantener | Falla. 6,51 contra 21,08 | Falla. −0,51 contra 21,08 |
| 5 | Intervalo de confianza | **Aprueba.** Límite inferior de +0,529 % por operación | Falla. −0,157 % |
| 6 | Corrección por intentos | Falla. 0,397 y se exigía 0,95 | Falla. 0,000 |
| 7 | Sensibilidad | **Aprueba.** Ganan 6 de 6 | Falla. Gana 1 de 8 |
| 8 | Tipo de mercado | Falla. BTC activó la parada de 15 % el 27 de octubre de 2022 | Falla. Las dos cuentas activaron la parada |

| Cifra | Tendencia | FVG | Comprar y mantener |
| --- | --- | --- | --- |
| Ganancia total | +68,6 % | −6,5 % | +1.683 % |
| Caída máxima | 10,6 % | 12,8 % | 79,9 % |
| Sharpe anual | 1,19 | −0,18 | 1,04 |
| Operaciones cerradas | 53 | 357 | 2 compras |

## Qué se aprende

**FVG no muestra ventaja.** Rinde como entrar al azar: supera al 56 % de las versiones aleatorias. En BTC y ETH, con estas reglas, el hueco no aporta información.

**Tendencia muestra algo, pero no alcanza.** Le gana a todas las versiones al azar, no depende de un número exacto y, con cuentas nuevas desde 2023, conserva casi todo su Sharpe. Sus debilidades son reales:

- La mayor parte de la ganancia viene de 2020 y 2021: 11.296 de 13.728 USDT.
- Tres operaciones de 53 suman dos tercios de la ganancia.
- La cuenta de BTC se detuvo en octubre de 2022 y no volvió a operar.

## Debilidades de las pruebas mismas

Se encontraron después de ver el resultado, así que **no cambian el veredicto**:

- **Prueba 3.** Baraja BTC y ETH por separado. Como se mueven juntas, eso puede hacer pasar un solo acierto por dos (lo mostró la crítica de ChatGPT a la ronda 2). Al mover las dos juntas, tendencia también supera a 1.000 de 1.000.
- **Prueba 4.** Compara la ganancia total de una estrategia que invierte una parte pequeña del capital con otra que lo invierte todo. Eso favorece a comprar y mantener.
- **Prueba 5.** Trata cada operación como independiente, pero BTC y ETH a veces ganan con el mismo movimiento: dos operaciones simultáneas de octubre de 2020 suman el 58 % de la ganancia de tendencia. Si se agrupan las que coinciden en el tiempo, el límite inferior baja de +0,529 % a +0,291 %, y aprueba igual.
- **Prueba 6.** Mezcla las variantes de ideas muy distintas. Eso agranda la varianza y sube el Sharpe que se atribuye a la suerte (1,31 anual).

Aunque se quitaran la 4 y la 6, tendencia fallaría la 8: la cuenta de BTC cayó 15,04 % desde su máximo y se detuvo.

## Propuestas para la próxima hipótesis

Kaiser debe aprobarlas antes de probar una hipótesis nueva. No se aplican a tendencia ni a FVG. Quedaron definidas en `HIPOTESIS_RONDA2.md`.

- **Prueba 4:** comparar con comprar y mantener a igual riesgo.
- **Prueba 5:** remuestrear juntas las operaciones que coinciden en el tiempo.
- **Prueba 6:** definir otra forma de medir cuánto varían los intentos. Usar solo las variantes de una misma idea sería demasiado blando, porque son casi iguales: con las 7 de tendencia daría 0,994.
- **Orden demostrable:** subir a GitHub la hipótesis aprobada antes de correr nada.

## Verificación

- La segunda versión del motor (`_motor_simple`) da las mismas 820 ejecuciones y el mismo capital.
- El Sharpe corregido reproduce el ejemplo publicado por sus autores (0,9004).
- `tests_validacion.py`: una regla que hace trampa aprueba las ocho y las reglas al azar no.
- El registro contiene las 17 variantes, incluidas las de sensibilidad.
