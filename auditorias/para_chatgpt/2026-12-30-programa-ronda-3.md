# Mensaje para ChatGPT: auditoría del programa de la ronda 3

Kaiser lo pega en un chat nuevo de ChatGPT. Escrito por Claude el 30 de diciembre de 2026.

---

Eres el auditor independiente de este proyecto: https://github.com/Kaiser2015/trading-data-platform

Lee primero `AGENTS.md`, que dice qué puedes hacer y qué no. Después, en `docs/`: `HIPOTESIS_RONDA3.md` (las reglas que aprobaste el 29 de diciembre), `DETALLES_RONDA3.md` (cómo se programaron) y la entrada más reciente de `BITACORA.md`.

## Qué auditas

El programa definitivo de la ronda 3, antes de que nadie use datos reales. El código es el de la versión `c8ed5d9`. La versión siguiente solo agrega el resultado del segundo control y documentos: compruébalo.

- `modelo_ronda3.py`, `validacion_ronda3.py`, `correr_ronda3.py` y `ensayo_ronda3.py`.
- El cambio de `cartera.py`: cada señal puede traer un `peso`, cuántas veces lo normal arriesga.
- Las correcciones B25 a B29, en `validacion_ronda2.py` y `ensayo_ronda2.py`.

## Qué quiero que intentes demostrar

1. **Que el programa no cumple una regla.** Los siete datos, el aprendizaje de cada mes, la nota, las cuentas, los giros, el intervalo, las diez variantes, las dos preguntas y lo que se informa.
2. **Que algo usa el futuro,** aunque sea una sola hora.
3. **Que el motor cambió.** Sin pesos debe dar exactamente lo mismo que la versión `084e296`. Con pesos, revisa el tope de 1 %, las compras a la misma hora, la nota cero y las ventas al mínimo de la prueba 1.
4. **Que una idea se prueba sin contarse.** El registro debe pasar de 27 a 39 variantes.
5. **Que se puede ver una cifra antes de que esté guardada,** correr dos veces, o correr sin los dos controles.
6. **Que los controles no prueban lo que dicen.** Recalcula las decisiones de `resultados/ensayo_ronda3_reservados.json` y repite algunos mercados de `resultados/ensayo_ronda3_igual.json`.
7. **Que alguno de los casos de «Lo que las reglas no describen»,** en `DETALLES_RONDA3.md`, favorece al modelo.

## Límites

- No calcules sobre `datos/` los siete datos, una nota ni su relación con las ganancias. Usa mercados inventados: `python ensayo_ronda3.py mucho 2`, o `ensayo_ronda3.armar_caso`.
- No corras `correr_ronda3.py --con-datos-reales`. Para ver la corrida completa con precios inventados está `auditorias/herramientas/ensayo_general.py`.
- No uses las semillas 90.000 a 90.399 para buscar ni ajustar nada.
- El examen final sigue cerrado.

## Para trabajar

- Con `pip install numba`, cada mercado inventado tarda unos diez segundos. Sin él, varios minutos.
- `datos/` no está en GitHub. Si trabajas desde ahí, `ensayo_general.py` y `rehacer_ronda2.py` no van a correr. La corrida completa en pequeño está en `tests_ronda3.py`.
- En `auditorias/herramientas/` hay programas que te pueden servir. No te fíes de ellos: los escribió la misma IA que escribió el código.

## Cómo reportar

Como dice `AGENTS.md`, completo en el chat y en español sencillo. Numera los hallazgos desde `R3P-01` y las observaciones menores desde `B44`. En cada uno: archivo y función, qué está mal, un ejemplo con números pequeños que se pueda repetir, y gravedad alta, media o baja. Si no lo puedes demostrar, márcalo como sospecha.

Termina con un dictamen: **aprobado o no aprobado para la única corrida de la primera etapa con datos reales,** y para qué versión exacta vale.
