# Las dos hipótesis de la etapa 3

**Estado:** aprobada por Kaiser el 24 de diciembre de 2026, antes de probar ninguna de las dos.

Las reglas y los límites se escribieron antes de ver cualquier ganancia. Solo se contó cuántas señales da cada regla. Si algo de este archivo cambia después de ver un resultado, cuenta como una variante nueva.

## 1. Tendencia

**Idea:** cuando el precio supera el máximo de las últimas semanas, tiende a seguir subiendo por un tiempo. Hay estudios académicos que lo apoyan en cripto.

| Regla | Valor |
| --- | --- |
| Encender la señal | El cierre de la vela supera el máximo de las 480 velas anteriores (20 días) |
| Apagar la señal | El cierre cae por debajo del mínimo de las 240 velas anteriores (10 días) |
| Stop | 2 ATR **diarios**: promedio de 14 días completos, sin contar el día en curso |
| Parámetros | `velas_entrada = 480`, `velas_salida = 240` |

El stop usa el ATR diario porque la operación dura días o semanas. Con el de 1 hora quedaría a cerca de 1,5 % de la entrada, y cualquier movimiento normal lo tocaría.

**Señales en los datos de diseño:** 38 en BTC y 35 en ETH, unas 6 por año en cada uno.

**Punto débil:** son pocas operaciones. Aunque la idea sea buena, puede no pasar las pruebas de suerte.

## 2. Fair Value Gap (FVG)

**Idea:** cuando el precio sube tan rápido que deja un hueco entre velas, al volver a ese hueco encuentra compradores y rebota. Viene de la comunidad SMC y no tiene respaldo académico.

| Regla | Valor |
| --- | --- |
| Hueco | El mínimo de la vela `t` queda por encima del máximo de la vela `t-2` |
| Tamaño mínimo | 0,5 ATR de 1 hora, para que el hueco sea mayor que el costo de entrar y salir |
| Encender la señal | En las 24 velas siguientes, una vela toca el borde superior del hueco y cierra por encima del borde inferior |
| Anular el hueco | Una vela cierra en el borde inferior o por debajo, o pasan 24 velas |
| Apagar la señal | Una vela cierra por debajo del borde inferior, o pasan 24 velas desde que se encendió |
| Varios huecos | Solo cuenta el más reciente. Con la señal encendida se ignoran los nuevos |
| Stop | 2 ATR de 1 hora |
| Parámetros | `tamano_minimo = 0.5`, `vigencia = 24`, `permanencia = 24` |

Solo se usan huecos alcistas, porque la versión 1 no vende en corto.

**Señales en los datos de diseño:** 696 en BTC y 756 en ETH, unas 120 por año en cada uno.

**Punto débil:** opera mucho, así que los costos pesan.

## Las ocho pruebas, definidas

Se suman las dos cuentas, BTC y ETH, con 10.000 USDT simulados cada una. También se muestra cada activo por separado, pero decide la suma. La parada por caída de 15 % está encendida siempre.

| N.º | Prueba | Cómo se calcula | Aprueba si |
| --- | --- | --- | --- |
| 1 | Costos | Tres corridas: costos por 1,5; todos los stops al mínimo de la vela; 1.000 mezclas al azar (semillas 0 a 999, probabilidad 0,5) | Gana en las dos primeras y en al menos 950 de las 1.000 mezclas |
| 2 | Datos nuevos | Sharpe de 2020 a 2022 contra Sharpe de 2023 a noviembre de 2025, con cuenta nueva en cada tramo | Los dos son positivos y el segundo es al menos el 70 % del primero |
| 3 | Contra el azar | 1.000 versiones que barajan los períodos con y sin señal: mismo número y duración de señales, en otras fechas | Termina con más capital que al menos 950 |
| 4 | Contra comprar y mantener | Ganancia total dividida entre caída máxima, con mitad en BTC y mitad en ETH | La de la estrategia es mayor |
| 5 | Intervalo de confianza | 10.000 remuestreos de la ganancia neta de cada operación, en porcentaje del capital | El límite inferior del 95 % es mayor que cero |
| 6 | Corrección por intentos | Deflated Sharpe con todas las variantes del registro, incluidas las de la prueba 7 | Es al menos 0,95 |
| 7 | Sensibilidad | Cada parámetro y la distancia del stop, 20 % arriba y 20 % abajo, de a uno | Gana en todas |
| 8 | Tipo de mercado | Cada mes de cada activo es de subida (más de +5 %), de caída (menos de −5 %) o lateral | No se activa la parada, y en ningún tipo pierde más de 15 % en total |

**Si aprueba las ocho,** pasa al examen final, que se abre una sola vez. **Si falla una,** se descarta y se escribe por qué. No se ajustan los números para que pase.

## Qué se espera

Lo más probable es que al menos una falle, y puede que fallen las dos. Descartar una idea con evidencia es un resultado válido del proyecto.
