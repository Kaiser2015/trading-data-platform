# Relevo: para seguir en un chat nuevo

Actualizado el 30 de diciembre de 2026. Se pone al día al cerrar cada etapa. Con este archivo y los que nombra, un chat nuevo de Claude puede seguir sin haber visto los anteriores.

## Dónde vamos

Etapa 3, ronda 3: aprendizaje automático sobre la estrategia de tendencia. Las reglas están aprobadas (`HIPOTESIS_RONDA3.md`), y **el programa está terminado** (`DETALLES_RONDA3.md`). Nadie ha calculado nada de esta ronda con datos reales, y el examen final sigue cerrado.

Es la versión `c8ed5d9`, y pasó sus dos controles el 30 de diciembre: da lo mismo que el de ensayo en 280 mercados inventados, y en los 800 reservados salieron 16 y 15 mejoras demostradas, con un máximo de 29 por grupo. **Sigue la auditoría de ChatGPT** (tarea R3.5).

## Qué sigue

1. **ChatGPT audita** en un chat nuevo. El mensaje está en `auditorias/para_chatgpt/2026-12-30-programa-ronda-3.md`. Kaiser trae el enlace del informe a un chat nuevo de Claude.
2. **Claude repite cada hallazgo,** lo corrige con una prueba o lo responde, y lo deja escrito en `auditorias/`. Si cambia el programa, se repiten los dos controles.
3. **Con la aprobación de ChatGPT, Claude corre la primera etapa,** una sola vez: `python correr_ronda3.py --con-datos-reales`. Necesita `datos/` de la carpeta de Kaiser. Antes de esa aprobación no se usa ningún dato real.
4. **Después de guardada,** se rehace por otro camino con `auditorias/herramientas/rehacer_mercado.py --corrida`, se escriben los resultados y ChatGPT intenta tumbar el veredicto.
5. Las ocho pruebas son la segunda etapa. Se programan solo si la primera dice que hacen falta.

ChatGPT ya avisó qué va a mirar si se llega a las ocho pruebas: que cada nota siga con su señal al reordenar el calendario de la prueba 3, y que en la 6b todas las variantes reciban los mismos meses sorteados.

## Cómo se trabaja

- **Es un proyecto y no un curso.** Claude construye, ChatGPT audita, Gemini repite cálculos y Kaiser decide. Las reglas completas están en `CLAUDE.md`.
- **Con Kaiser:** español sencillo, sin inglés ni jerga de estadística. Respuestas cortas, pocos pasos y los comandos exactos de PowerShell.
- **Con ChatGPT:** Claude escribe el mensaje y Kaiser lo pega. ChatGPT responde en su chat, y Kaiser trae el enlace. Claude lo lee completo en el navegador integrado de la app de escritorio.
- **Cada hallazgo** se repite primero con mercados inventados. Después se corrige, con una prueba que falle sin la corrección, y se responde en `auditorias/`.
- **Si cambia el programa de la ronda 3,** aunque sea una letra, hay que repetir los dos controles: `python ensayo_ronda3.py --igual`, y después los mismos 800 reservados. La corrida anterior no se borra.
- **Claude no sube nada a GitHub.** Deja los archivos en la carpeta de Kaiser, y él los sube.
- **Todo programa que sostenga una decisión se guarda en el proyecto,** también los que solo comparan opciones.
- **Chats nuevos:** al cerrar cada etapa, en Claude y en ChatGPT. Claude avisa cuándo.

## Cómo se entrega

1. Trabajar sobre una copia. El código y los documentos están en GitHub. Los datos solo están en la carpeta de Kaiser, porque `datos/` no se sube.
2. Correr todas las pruebas. Las de las rondas 2 y 3, también con pandas 2.2.3 y sin numba.
3. Copiar a la carpeta de Kaiser en tandas pequeñas, porque a veces le falla internet. Después, comparar byte por byte.
4. Poner al día `BITACORA.md`. Si cambian, también `DECISIONES.md`, `PLAN.md`, este archivo y el plan maestro.
5. Terminar con los pasos para Kaiser: los comandos para GitHub y, si toca, el mensaje para ChatGPT.

## Herramientas

Están en `auditorias/herramientas/`, y cada una explica cómo se usa. Trabajan en copias temporales.

| Herramienta | Qué hace |
| --- | --- |
| `errores_plantados.py` | Planta errores en el código, de a uno, y mira si las pruebas los notan |
| `rehacer_mercado.py` | Rehace la primera etapa siguiendo solo las reglas, con otro código. Sirve con mercados inventados y con una corrida ya guardada |
| `ensayo_general.py` | La corrida completa con la descarga de verdad y precios inventados |
| `cortes_al_azar.py` | Mata la corrida en momentos al azar y comprueba que quede guardado todo o nada |
| `comparar_motores.py` | Compara el motor de hoy con el de otra versión |
| `rehacer_ronda2.py` | Rehace las 14 cuentas de la ronda 2 con el motor de hoy |

**Corridas largas.** El primer control tarda media hora con dos núcleos, y los 800 reservados, hora y media. Los dos guardan cada mercado apenas termina, y siguen donde iban si algo se corta.

## Pendientes que no son de esta ronda

- Antes de otra descarga: las observaciones B22 y B23 (`DETALLES_RONDA2.md`).
- Antes de la etapa 4: confirmar la comisión real de Binance.
- Antes de la tarea 16: `.env` fuera de OneDrive.

## Enlaces

- Repositorio: <https://github.com/Kaiser2015/trading-data-platform>
- Plan maestro, privado: <https://claude.ai/artifact/PhQRsKDnHwhanjrGXqPddT>
