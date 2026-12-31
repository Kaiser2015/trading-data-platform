# Plan del proyecto

Un sistema que opera criptomonedas en modo simulado, con reglas probadas sobre datos reales y costos incluidos. Empezó con BTC y ETH, y crece por rondas: más monedas, aprendizaje automático (ML), datos del mercado y noticias. El éxito se mide por un proceso confiable, no por una cifra de ganancia.

Este archivo es un resumen. El plan completo y el estado de cada tarea están en el [plan maestro](https://claude.ai/artifact/PhQRsKDnHwhanjrGXqPddT), que es privado. Si los dos no coinciden, manda el plan maestro.

## Etapas

| Etapa | Se cierra cuando |
| --- | --- |
| 0. Preparación | Pasan las 28 pruebas en el computador de Kaiser y las claves están protegidas |
| 1. Datos reales | Hay 83 meses verificados, sin duplicados y con los huecos explicados |
| 2. Motor con costos y riesgo | Un cálculo independiente da las mismas operaciones y la misma ganancia |
| 3. Estrategias y validación | La estrategia aprueba las ocho pruebas |
| 4. Simulación | 90 días y 30 operaciones, sin fallas graves |
| 5. Decisión | Kaiser escribe si sigue, cambia o se detiene |

## Rondas de la etapa 3

En cada ronda entra una sola cosa nueva, y se queda solo si mejora al sistema anterior. El examen final se abre una vez, con el sistema completo. El bot se construye después.

| Ronda | Qué entra | Estado |
| --- | --- | --- |
| 1 | Tendencia y FVG, solo en BTC y ETH | Hecha: las dos se descartaron (`RESULTADOS_ETAPA3.md`) |
| 2 | Unas 30 monedas en una sola cuenta | Hecha: no mejora, y se descartó (`RESULTADOS_RONDA2.md`). ChatGPT sostuvo el veredicto |
| 3 | ML: un modelo sencillo decide qué señales seguir y cuánto invertir | Reglas aprobadas el 29 de diciembre de 2026 (`HIPOTESIS_RONDA3.md`). Programa terminado el 30, con sus dos controles aprobados (`DETALLES_RONDA3.md`). Sigue la auditoría de ChatGPT |
| 4 | Perfil de volumen, flujo de órdenes, volatilidad y datos de futuros | Pendiente |
| 5 | Noticias, ánimo del mercado, datos de la blockchain y eventos económicos | Pendiente |
| 6 | Redes neuronales (opcional) | Pendiente |
| 7 | Otros mercados (opcional) | Pendiente |

## Quién hace qué

- **Claude** construye. Es la única IA que cambia el código.
- **ChatGPT** audita el código.
- **Gemini** repite los cálculos desde la descripción, sin ver el código.
- **Kaiser** decide y es el único que maneja claves.

## Reglas

1. Nada usa datos del futuro.
2. Ningún resultado se muestra sin costos.
3. Todo experimento se registra, también los que salen mal.
4. El examen final (`datos/velas_1h_examen.parquet`) se abre una sola vez. De las demás monedas no se descarga nada desde diciembre de 2025.
5. Un resultado demasiado bueno se audita antes de celebrarlo.
6. Las claves viven solo en `.env`, nunca en un chat ni en GitHub, y sin permiso de retiro.
7. Ninguna IA mueve dinero real.
8. Las reglas de cada ronda se aprueban y se suben a GitHub antes de probar nada.
