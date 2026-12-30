# Relevo: para seguir en un chat nuevo

Actualizado el 29 de diciembre de 2026. Se pone al día al cerrar cada etapa. Con este archivo y los que nombra, un chat nuevo de Claude puede seguir sin haber visto los anteriores.

## Dónde vamos

Etapa 3, ronda 3: aprendizaje automático sobre la estrategia de tendencia. **Las reglas están aprobadas** por ChatGPT y por Kaiser (`HIPOTESIS_RONDA3.md`). Nadie ha calculado nada de esta ronda con datos reales, y el examen final sigue cerrado.

**Sigue la tarea R3.4: el programa definitivo.**

## Qué hay que hacer en la R3.4

Mandan las reglas, sobre todo «Cómo se decide», «Las cuentas, con detalle» y «Orden de trabajo». Antes de escribir código, Claude propone un plan y espera la aprobación de Kaiser.

1. **El motor.** El riesgo de cada señal entra a `cartera.py` como un dato más. El programa de ensayo cambia el código del motor al vuelo, y el definitivo no puede hacerlo. Si todas las señales arriesgan lo normal, debe dar lo mismo que hoy, cifra por cifra, también en la ronda 2.
2. **Las correcciones B25 a B29.** Están en `DETALLES_RONDA2.md`, en «Antes de usar otra vez este código».
3. **El modelo.** Los siete datos, el aprendizaje de cada mes, las notas, la decisión y todo lo que las reglas piden informar.
4. **La corrida única,** con el procedimiento de `correr_ronda2.py`: reservar el registro, calcular, guardar todo en `registro.db` y solo entonces mostrar. Es la primera etapa. Las ocho pruebas son la segunda, y se programan solo si hacen falta.
5. **Los dos controles.** Dar lo mismo que `exploracion_ronda3.py` en los primeros 40 mercados de cada escenario, y después correr los 800 reservados (semillas 90.000 a 90.399). Los reservados se corren una sola vez, con el programa ya terminado.
6. **La auditoría de ChatGPT,** en un chat nuevo de ChatGPT. Antes de ella no se usa ningún dato real.

ChatGPT ya avisó qué va a mirar si se llega a las ocho pruebas: que cada nota siga con su señal al reordenar el calendario de la prueba 3, y que en la 6b todas las variantes reciban los mismos meses sorteados.

## Cómo se trabaja

- **Es un proyecto y no un curso.** Claude construye, ChatGPT audita, Gemini repite cálculos y Kaiser decide. Las reglas completas están en `CLAUDE.md`.
- **Con Kaiser:** español sencillo, sin inglés ni jerga de estadística. Respuestas cortas, pocos pasos y los comandos exactos de PowerShell.
- **Con ChatGPT:** Claude escribe el mensaje y Kaiser lo pega. ChatGPT responde en su chat, y Kaiser trae el enlace. Claude lo lee completo en el navegador integrado de la app de escritorio.
- **Cada hallazgo** se repite primero con mercados inventados. Después se corrige, con una prueba que falle sin la corrección, y se responde en `auditorias/`.
- **Claude no sube nada a GitHub.** Deja los archivos en la carpeta de Kaiser, y él los sube.
- **Chats nuevos:** al cerrar cada etapa, en Claude y en ChatGPT. Claude avisa cuándo.

## Cómo se entrega

1. Trabajar sobre una copia. El código y los documentos están en GitHub. Los datos solo están en la carpeta de Kaiser, porque `datos/` no se sube.
2. Correr todas las pruebas. Las de las rondas 2 y 3, también con pandas 2.2.3 y sin numba.
3. Copiar a la carpeta de Kaiser en tandas pequeñas, porque a veces le falla internet. Después, comparar byte por byte.
4. Poner al día `BITACORA.md`. Si cambian, también `DECISIONES.md`, `PLAN.md`, este archivo y el plan maestro.
5. Terminar con los pasos para Kaiser: los comandos para GitHub y, si toca, el mensaje para ChatGPT.

## Herramientas

- `auditorias/herramientas/errores_plantados.py` planta errores en el código, de a uno, y mira si las pruebas los notan. La lista de la ronda 3 tiene 74. El programa definitivo necesita la suya.
- `auditorias/herramientas/rehacer_mercado.py` rehace un mercado inventado siguiendo solo las reglas escritas, con otro código.
- **Corridas largas.** El ensayo completo son 2.600 mercados, y tarda entre cuatro y cinco horas con dos núcleos. Cada proceso usa hasta 1,5 GB de memoria. Conviene guardar cada mercado apenas termina, para poder seguir si algo se corta.

## Pendientes que no son de esta ronda

- Antes de otra descarga: las observaciones B22 y B23 (`DETALLES_RONDA2.md`).
- Antes de la etapa 4: confirmar la comisión real de Binance.
- Antes de la tarea 16: `.env` fuera de OneDrive.

## Enlaces

- Repositorio: <https://github.com/Kaiser2015/trading-data-platform>
- Plan maestro, privado: <https://claude.ai/artifact/PhQRsKDnHwhanjrGXqPddT>
