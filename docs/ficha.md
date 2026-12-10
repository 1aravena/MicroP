# Ficha del proyecto · MicroP

| Campo | Decisión |
| --- | --- |
| Proyecto y equipo | Monitor de aproximación a un acceso de maqueta, Grupo C. Identificador provisional `eqC`, configurable en `TEAM`. |
| Uno R3 | Distancia HC-SR04 en cm (Trig D4, Echo D5) y nivel digital de sonido en D6. UART GPIO hacia Raspberry Pi Zero 2 W, 115200 8N1 y adaptación de niveles. |
| Nano 33 BLE | PIR en D6 y radar en D7. USB serie directo al PC Windows. |
| Variable crítica | Distancia del Uno al acceso en centímetros. Distancia válida según rango nominal de 2 a 400 cm. |
| Horizonte | 20 s provisionales mediante `HORIZON_S`. Ajustar con aproximaciones reales y medición de predicción, decisión, enlace y LED. Cambiar el horizonte requiere otro entrenamiento. |
| Actuador | LED integrado del Nano, señal visible de aproximación en la maqueta. |
| Regla | Encender si la distancia pronosticada disminuye y queda por debajo de 45 cm. Duración 4 s. Ambos valores son provisionales y se controlan en `politicas.json`. |
| Comportamiento del LED | Arranca apagado y se apaga al terminar la duración de cada orden. Se retiró el modo seguro de 60 s sin comunicación exigido por la pauta. |
| Límites provisionales | Hasta 6 acciones y 6 alertas en una hora, con 60 s entre acciones. Una orden manual confirmada tiene prioridad por 600 s. |
| Datos | Sensores reales separados de las series simuladas. El entrenamiento de producción usa distancia real y la compuerta MAE. |

Se aplica la adaptación autorizada por el docente según el encargo. Se usa un Arduino por anfitrión. El Uno conecta por UART GPIO con adaptación de nivel. El Nano usa USB serie. La Pi se une a Windows por Ethernet USB Gadget debido al Wi-Fi averiado. El BH1750 averiado queda fuera del flujo de datos. El LED representa una alerta, sin operar una cerradura.

El árbitro vive en el PC porque el Nano está conectado a él. Si se pierde el enlace USB, el PC puede asumir el mandato compartido y la Pi conserva su panel y mediciones con liderazgo local. El requisito de relevo con alcance completo ante la caída del PC debe confirmarse con el docente para este montaje. La aprobación formal de la ficha y los parámetros definitivos se confirman con el docente y el montaje.
