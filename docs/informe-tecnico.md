# MicroP · Solemne 3

## Informe técnico de aproximación al acceso

**Grupo C · 8 de diciembre de 2026**

El Uno R3 mide distancia ultrasónica en D4/D5 y sonido digital en D6. Transmite a la Raspberry Pi Zero 2 W por UART GPIO con adaptación de nivel. El Nano 33 BLE mide PIR en D6 y radar en D7, y acciona su LED integrado. Su enlace con el PC es USB serie. La red local entre Pi y PC usa Ethernet sobre USB Gadget debido a la avería del Wi-Fi. El BH1750 averiado queda fuera del montaje de esta versión.

### 1. Aporte del agente

El firmware mide y mantiene un estado seguro. El agente usa una tendencia estimada con muestras anteriores y anticipa una distancia futura. Puede explicar el motivo de la alerta, contrastar la proyección con la lectura al horizonte y conservar un registro de aciertos, errores y órdenes descartadas. La evidencia física de anticipación se toma en la maqueta.

### 2. Acciones autónomas

La política permite encender el LED durante 4 s si la proyección decreciente a 20 s baja de 45 cm. Son parámetros provisionales. La política admite 6 acciones y 6 alertas por hora con separación mínima de 60 s. El PC comprueba los límites y suspende al agente por 10 min tras una orden manual. El Arduino valida el ID, el plazo, la acción y la duración. El LED cae a apagado al vencer la duración o tras 60 s sin contacto válido.

### 3. Comparación con persistencia

En la serie **simulada** de laboratorio el modelo obtuvo **64,39 cm de MAE**, frente a **99,98 cm** de persistencia. Ambos usan los mismos 433 ejemplos de validación después de un corte temporal con margen; se usaron 943 ejemplos de entrenamiento. El ajuste usa la variación de distancia en los 2 s anteriores. El ensayo de distancia constante produjo MAE 0 para ambos; la compuerta rechazó el empate. Queda pendiente medir MAE en datos reales. Solo se publica un modelo real con MAE estrictamente inferior y artefacto verificable.

<!-- page -->

## Redes, medición y planes gratuitos

### 4. Conexiones salientes

Los Arduino se comunican por serial con sus anfitriones. El bridge lo inicia la Pi hacia el PC por la red de laboratorio. El líder inicia las conexiones HTTPS hacia Hugging Face y Drive; GitHub Actions inicia sus propias conexiones salientes. Esto elimina la necesidad de exponer un receptor de órdenes a internet y reduce la superficie para acceso directo no autorizado. MQTT aplica ACL por rol, y la API manual y el árbitro usan claves independientes en la LAN.

### 5. QoS y cortes

Telemetría y órdenes usan QoS 1. El puente confirma el reenvío de una lectura en SQLite tras el PUBACK. La clave nodo, sesión y secuencia deduplica las repeticiones. El bridge y los brokers tienen persistencia. Las órdenes viajan sin retención y su vencimiento se valida aunque crucen un enlace MQTT 3.1.1. El árbitro del PC verifica el mandato y la reserva, y el Nano verifica el plazo en millis(). El cambio de líder no revive órdenes antiguas.

### 6. Discrepancia entre lecturas

ElecFreaks indica rango de 2 a 400 cm y precisión nominal de hasta 3 mm para el HC-SR04. Con un blanco fijo, una diferencia superior a 0,6 cm entre dos lecturas válidas es un criterio provisional para revisar geometría y repetibilidad. En movimiento, la diferencia puede ser la tendencia que se desea medir. El sistema usa la última muestra dentro de rango y vigente; una medición sin eco útil pasa a nula y suspende el pronóstico. PIR, radar y sonido son binarias y no miden distancia. Falta calibrar con el blanco real y registrar la dispersión.

### 7. Límite del plan gratuito

El diseño evita depender de que una cuenta de servicio pueda crear archivos propios en Mi unidad. Usa Apps Script con la identidad de quien posee la carpeta y una clave de aplicación. Los informes se guardan localmente para tolerar desconexiones y cuotas del servicio, y se reintentan con ID estable. El endpoint de la demo y sus cuotas efectivas quedan por verificar. La ejecución local evita depender del arranque de un runner para la alerta física.

Fuentes: [HC-SR04, ElecFreaks](https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf) · [Cuotas, Google Apps Script](https://developers.google.com/apps-script/guides/services/quotas) · [Rúbrica de Solemne 3].

<!-- page -->

## Pruebas de caos y registro de evidencia

### 1 · Retiro de un Arduino

Prueba automática de caducidad y separación de histórico. En la maqueta, retirar cada nodo por turno y registrar el tiempo hasta que figure fuera de línea (meta <30 s), junto con una captura de la otra placa enviando.

### 2 · Pérdida y retorno del líder

Con reloj controlado se verificó vencimiento a 15 s y devolución de la autoridad al recuperar la Pi. Una orden de un mandato anterior se descartó. Cronometrar el apagado y la asunción del PC (meta <30 s), y registrar que la distancia actual desaparece mientras el histórico sigue disponible.

### 3 · Broker detenido

En dos Mosquitto reales conectados por loopback, se detuvo y reinició el de Pi. Las nueve lecturas de prueba llegaron al PC con secuencias 0 a 8, en orden y sin filas duplicadas. La placa del ensayo fue sustituida por entradas de prueba. Falta repetir en el enlace USB de la maqueta.

### 4 · Corte de internet

La misma red LAN presta el panel y el control manual. La caché del modelo validado y de política sostiene las reglas locales. Falta capturar una alerta durante el corte, el informe pendiente y su sincronización al restaurar internet.

### 5 · ACL y orden vencida

El usuario Uno recibió un PUBACK de denegación al publicar en el canal de órdenes. Un banco C++ que ejecuta el sketch del Nano con reloj y pines simulados comprobó expiración, rechazo de ID repetido, fin de pulso y watchdog de 60 s. Falta capturar el ACK negativo del Nano real y el LED apagado.

### 6 · Aproximación al acceso

Se compiló el firmware de ambas placas. Falta un ciclo con datos, modelo y LED reales, más el informe Drive. Registrar hora de predicción y vídeo del LED y comprobar que su diferencia es menor al horizonte seleccionado.

### 7 · LLM indisponible

Un adaptador opcional que falla produjo la misma decisión y el mismo motivo que la ejecución por reglas. La regla local permanece disponible sin un servicio LLM.

**Estado de entrega.** Validación de software local y archivos base del agente verificados en Drive. Quedan por completar las mediciones físicas, la publicación del modelo real si supera la compuerta, el despliegue del endpoint de Drive, el registro audiovisual y la etiqueta de la versión final.
