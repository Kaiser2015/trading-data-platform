# Plan de la versión 1

Un bot que opera BTC y ETH en modo simulado, con reglas probadas sobre datos reales y costos incluidos. El éxito se mide por un proceso confiable, no por una cifra de ganancia.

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

## Quién hace qué

- **Claude** construye. Es la única IA que cambia el código.
- **ChatGPT** audita el código.
- **Gemini** repite los cálculos desde la descripción, sin ver el código.
- **Kaiser** decide y es el único que maneja claves.

## Reglas

1. Nada usa datos del futuro.
2. Ningún resultado se muestra sin costos.
3. Todo experimento se registra, también los que salen mal.
4. El examen final (`datos/velas_1h_examen.parquet`) se abre una sola vez.
5. Un resultado demasiado bueno se audita antes de celebrarlo.
6. Las claves viven solo en `.env`, nunca en un chat ni en GitHub, y sin permiso de retiro.
7. Ninguna IA mueve dinero real.
