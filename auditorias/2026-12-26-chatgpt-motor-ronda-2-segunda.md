# ChatGPT, segunda auditoría del motor de la ronda 2 (26 de diciembre de 2026)

Informe completo: <https://chatgpt.com/s/t_6b302be6221481918f5b00ccfca7286a>. Revisó la versión `ec3ee98`, sin correr la estrategia con datos reales. Este archivo resume los hallazgos y da la respuesta de Claude.

**Dictamen: no aprobado.** Da por resueltos ocho de los diez hallazgos de la primera auditoría y respalda el límite de 995 en la prueba 3. Encontró tres problemas más y tres observaciones menores.

Claude repitió cada ejemplo y obtuvo las mismas cifras. **Los seis tienen razón, y los seis están corregidos.**

| N.º | Hallazgo | Gravedad | Comprobación | Respuesta |
| --- | --- | --- | --- | --- |
| R2-01 | Una vela con cero operaciones y volumen todavía podía esconder un stop | Alta | Se repite: el mínimo de 0,50 desaparecía y el motor veía 0,57 | **Corregido.** Una vela sin operaciones debe ser plana, sin volumen y al precio del cierre anterior. Si no, la descarga se detiene |
| R2-02 | El rival de la prueba 4 miraba si una moneda iba a volver a operar en el mes | Alta | Se repite: ganaba 1.868,42 o 4.298,24 según lo que pasara después | **Corregido.** En cada hora decide solo con lo que se sabe en esa hora, y no recupera dinero de una moneda sin mercado |
| R2-03 | Si faltaba el informe de la descarga, se aceptaban velas ya rechazadas | Media | Se repite | **Corregido.** Cada corrida revisa otra vez todas las velas guardadas, sin mirar los informes |
| B01 | El ensayo contaba como superado un empate roto por el redondeo | Baja | Se repite: 995 en el ensayo y 994 en la validación | **Corregido.** Los dos comparan con `supera` |
| B02 | Una señal corrida queda abierta si su moneda no opera en la última hora | Baja | Se repite | **Escrito y contado.** Queda abierta, a su último precio, y la validación informa cuántas son. Con los datos descargados serán cero: las 181 monedas vivas operan en la última hora |
| B03 | `al_menos` aceptaba cifras indefinidas | Baja | Se repite en las pruebas 6 y 8 | **Corregido.** Una cifra indefinida no alcanza ningún límite, y además detiene la validación |

Cada corrección tiene al menos una prueba que falla con el código anterior. `tests_ronda2.py` pasa de 87 a 94.

## R2-02: cómo quedó el rival

La falla la introdujo Claude al corregir el H07. El programa preguntaba si una moneda operaría en algún momento del mes, y con esa respuesta decidía el primer día. Ahora hace esto:

1. En la primera hora del mes ajusta todas las monedas que operan en esa hora.
2. Si alguna no opera, no la espera. Cuando vuelva a operar, si vuelve, repite el ajuste.
3. Lo que no se puede vender sigue contando a su último precio, y su dinero queda inmovilizado. Las compras usan solo el efectivo que hay, y si no alcanza se recortan todas por igual.

No hizo falta cambiar las reglas aprobadas. Ya decían que, si una moneda deja de operar, el rival «la conserva a su último precio». Era el programa el que no lo cumplía.

En las listas reales, esto le pasa al rival con ocho monedas: ERD, LEND, LUNA, RNDR, FTM, BNX, MATIC y EOS. Claude solo miró qué monedas operan y cuándo, sin precios.

ChatGPT notó además que la segunda versión del rival, la de las pruebas, repetía la misma suposición. Se escribió de nuevo, hora por hora. También hay una prueba general: cambia el futuro de un mercado en 35 momentos distintos, y exige que todo lo anterior quede idéntico.

## R2-01 y R2-03: qué se buscó en las velas reales

**Ninguna vela real se contradice.** Kaiser repitió la descarga con esta versión, que revisó otra vez todas las velas guardadas de los 711 pares y no encontró ninguna. Los datos salieron idénticos, byte por byte, a los que ya se habían revisado.

Antes de cambiar el programa, y con permiso de Kaiser, Claude también leyó por aparte 210 archivos originales, entre ellos los de las monedas que menos operan. De 6,3 millones de velas, 5.280 no tienen operaciones, y todas son planas, sin volumen y al precio del cierre anterior.

La revisión también se detiene ahora con operaciones sin volumen, valores infinitos, velas en desorden y un número de operaciones que no sea entero. Y se agregaron tres controles que ChatGPT no pidió:

- La descarga guarda la huella de cada archivo que deja, y la validación comprueba que ninguno haya cambiado.
- Si BTC o ETH no son los de la ronda 1, la descarga se detiene. Antes solo avisaba.
- La validación exige que las dos rondas usen los mismos cierres de BTC y ETH.

Los mercados inventados también tenían velas contradictorias en las horas sin operaciones. Ya son planas. El motor las reemplazaba por una hora plana de todas formas, así que los mercados que ve son los mismos: se comparó la huella de cinco.

## Los ensayos, repetidos

Se corrieron otra vez los 1.200 mercados con el código corregido: las ocho pruebas en 200 y la prueba 3 en los otros 1.000. **Todas las cifras guardadas de cada mercado salieron iguales a las de antes**, así que ningún porcentaje cambia: 0 de 200 aprueban las ocho, y la prueba 3 deja pasar 29 de 1.000 sin ventaja y reconoce 164 de 200 con ventaja. Los tres archivos de `resultados/` tienen la huella de esta versión, `cb57279a44ca`.

El R2-02 sí ocurre en esos mercados: en cada uno, unas ocho monedas dejan de operar estando en la lista. Aparte del ensayo se comparó el rival anterior con el corregido en los 200. El mejor rival cambió en 103, siempre en menos de 39 USDT, porque para no caer más que la estrategia invierte poco. Ningún resultado de la prueba 4 cambió. Un rival con todo el dinero invertido sí cambia mucho: en la mitad de los mercados, más de un 48 %.

## Dos observaciones sobre la prueba 3

- **La agitación.** ChatGPT calcula que, en los mercados inventados con una agitación de 3 o más, la suerte pasa la prueba 3 en 12 de 50. Está bien calculado, y queda escrito en `docs/DETALLES_RONDA2.md`. La validación mostrará la agitación real, y las reglas no se cambiarán después de verla.
- **La fecha del 995.** Es cierto que el límite y su comprobación se subieron juntos a GitHub, así que el historial no demuestra cuál fue primero. La constancia más antigua es la primera auditoría, que ya lo recomendaba.

## Qué revisar en la próxima auditoría

Los tres problemas y las tres observaciones. El límite de 995 y las reglas no cambiaron.
