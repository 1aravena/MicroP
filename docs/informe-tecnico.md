# MicroP · Solemne 3

## Informe técnico de aproximación al acceso

**Grupo C · 9 de diciembre de 2026**

El Uno R3 mide distancia ultrasónica en D4/D5 y sonido digital en D6. Transmite a la Raspberry Pi Zero 2 W por UART GPIO con adaptación de nivel. El Nano 33 BLE mide PIR en D6 y radar en D7, y acciona su LED integrado. Su enlace con el PC es USB serie. La red local entre Pi y PC usa Ethernet sobre USB Gadget debido a la avería del Wi-Fi. El BH1750 averiado queda fuera del montaje de esta versión.

### 1. Aporte del agente

El firmware mide y mantiene un estado seguro. El agente usa una tendencia estimada con muestras anteriores y anticipa una distancia futura. Puede explicar el motivo de la alerta, contrastar la proyección con la lectura al horizonte y conservar un registro de aciertos, errores y órdenes descartadas. La evidencia física de anticipación se toma en la maqueta.

### 2. Acciones autónomas

La política permite encender el LED durante 4 s si la proyección decreciente a 20 s baja de 45 cm. Son parámetros provisionales. La política admite 6 acciones y 6 alertas por hora con separación mínima de 60 s. El PC comprueba los límites y suspende al agente por 10 min tras una orden manual. El Arduino valida el ID, el plazo, la acción y la duración. El LED cae a apagado al vencer la duración o tras 60 s sin contacto válido.

### 3. Comparación con persistencia

Al horizonte de 20 s, modelo y persistencia empataron en **0,379 cm de MAE** en el primer piloto y **1,565 cm** en el segundo, con 298 y 81 ejemplos de validación. El tercero tuvo **446 ecos válidos de 2.242 muestras reales** y un empate de **62,346 cm** en 43 ejemplos de validación. La compuerta rechazó las tres versiones. El próximo ensayo debe comprobar el eco con el blanco fijo a varias distancias antes de recolectar recorridos completos.

<!-- page -->

## Redes, medición y planes gratuitos

### 4. Conexiones salientes

Los Arduino se comunican por serial con sus anfitriones. El bridge lo inicia la Pi hacia el PC por la red de laboratorio. El líder inicia las conexiones HTTPS hacia Hugging Face y Drive; GitHub Actions inicia sus propias conexiones salientes. Esto elimina la necesidad de exponer un receptor de órdenes a internet y reduce la superficie para acceso directo no autorizado. MQTT aplica ACL por rol, y la API manual y el árbitro usan claves independientes en la LAN.

### 5. QoS y cortes

Telemetría y órdenes usan QoS 1. El puente retira una lectura de su cola tras el PUBACK local y el acuse del backend que la guardó en el otro equipo. La clave nodo, sesión y secuencia deduplica las repeticiones. El bridge y los brokers tienen persistencia. Las órdenes viajan sin retención y su vencimiento se valida aunque crucen un enlace MQTT 3.1.1. El árbitro del PC verifica el mandato y la reserva. El Nano verifica el plazo en millis().

### 6. Discrepancia entre lecturas

ElecFreaks indica rango de 2 a 400 cm y precisión nominal de hasta 3 mm para el HC-SR04. Con un blanco fijo, una diferencia superior a 0,6 cm entre dos lecturas válidas es un criterio provisional para revisar geometría y repetibilidad. En movimiento, la diferencia puede ser la tendencia que se desea medir. El sistema usa la última muestra dentro de rango y vigente; una medición sin eco útil pasa a nula y suspende el pronóstico. PIR, radar y sonido son binarias y no miden distancia. Falta calibrar con el blanco real y registrar la dispersión.

### 7. Límite del plan gratuito

El diseño evita depender de que una cuenta de servicio pueda crear archivos propios en Mi unidad. Usa Apps Script con la identidad de quien posee la carpeta y una clave de aplicación. Los informes se guardan localmente para tolerar desconexiones y cuotas del servicio, y se reintentan con ID estable. El PC líder leyó la política y confirmó un informe de integración desde su cola hasta Drive. La ejecución local evita depender del arranque de un runner para la alerta física.

Fuentes: [HC-SR04, ElecFreaks](https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf) · [Cuotas, Google Apps Script](https://developers.google.com/apps-script/guides/services/quotas) · [Rúbrica de Solemne 3].

<!-- page -->

## Pruebas de caos y registro de evidencia

### 1 · Retiro de un Arduino

Los dos paneles mostraron secuencias crecientes por SSE. Al detener el puente del Nano, la Pi lo registró fuera de línea en 0,36 s y el Uno avanzó 295 secuencias durante el ensayo. El Nano se recuperó en ambos paneles. Queda repetir retirando físicamente cada cable, con una meta de 30 s.

### 2 · Pérdida y retorno del líder

En un reinicio del sistema de la Pi, el PC asumió en 15,59 s y su API respondió durante el ensayo. La API de la Pi regresó en 58,13 s. Ambos paneles recuperaron los dos nodos en 117,70 s, incluida la cola. En otro ensayo se detuvo el backend del PC y la Pi mostró liderazgo local en 14,44 s con el Uno vigente. El LED y la nube requieren un mandato del PC. El alcance local y el apagado completo del PC quedan para la demostración.

### 3 · Broker detenido

En la maqueta se detuvo el broker de Windows durante 9,03 s y el de la Zero 2 W durante 10,05 s en otro ensayo. La réplica se recuperó 8,44 s y 5,05 s después de los respectivos reinicios. Los lotes del Uno fueron de 46 y 43 lecturas y los del Nano de 37 y 34, sin huecos ni duplicados dentro de cada sesión.

### 4 · Corte de internet

La misma red LAN presta el panel y el control manual. La caché del modelo validado y de política sostiene las reglas locales. Falta capturar una alerta durante el corte, el informe pendiente y su sincronización al restaurar internet.

### 5 · ACL y orden vencida

El Mosquitto de Windows devolvió PUBACK 135 al publicar con la identidad del Nano en el canal de órdenes. Al enviar una orden vencida directamente por USB serie, el Nano real devolvió `ok:false` con el LED apagado. El firmware reportó modo seguro 59 s después de detener el puente. El banco C++ comprobó además que rechaza un ID repetido.

### 6 · Aproximación al acceso

Se compiló el firmware de ambas placas. El Nano confirmó una orden manual real y reportó el LED encendido durante 4,02 s. Falta provocar una acción automática con un modelo aprobado y comprobar que la alerta y el informe aparecen en Drive. Medir el tiempo desde la predicción hasta el LED.

### 7 · LLM indisponible

El banco simula que el adaptador opcional rechaza una credencial. El agente toma la misma decisión y conserva el motivo de la regla. El despliegue utiliza reglas sin un servicio LLM. La validez de esa evidencia para la demostración se confirma con el docente.

**Estado de entrega.** Telemetría real, paneles e integración con Drive verificados. Quedan por completar los ensayos de caos pendientes en la maqueta, el ciclo automático con LED e informe, la publicación de un modelo si gana en datos reales, el video y el tag de la versión final.
