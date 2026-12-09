# Matriz de implementación y evidencia

| Criterio | Implementación | Evidencia en esta sesión | Pendiente con la maqueta o la cuenta |
| --- | --- | --- | --- |
| Firmware · 15 | `firmware/uno/`, `firmware/nano/`, validación serie en `puente/` | Compilación Uno R3 y Nano 33 BLE con Arduino CLI. Banco C++ del sketch Nano con reloj y pines simulados: caducidad, rechazo de ID repetido, fin de pulso y watchdog de 60 s. | Cableado, rango útil, retirada de alimentación/enlace, LED y watchdog en placas reales. |
| Redes y MQTT · 15 | `broker/`, cola SQLite, Last Will, ACL por rol, QoS 1 | Dos Mosquitto reales en loopback verifican bridge, denegación y reenvío de secuencias 0–8 tras reinicio. El sensor es simulado por la prueba. | USB Gadget, efecto del corte de broker en los dos equipos y tiempo real de recuperación. |
| Clúster · 15 | `s3_cluster.py`, `s3_runtime.py`, mandatos del PC | Pruebas con reloj controlado de cesión, expiración, reinicio y filtrado de órdenes antiguas. Telemetría antigua queda como histórico. | Cronometrar relevo y retorno con Pi y PC. Medir actualización de panel. |
| Backend y panel · 15 | `backend/solemne3.py`, `frontend/` y workflow Pruebas | Pruebas REST de salud, estado, historial, decisiones, autenticación y orden manual. | Evidencia SSE durante el caos desde ambas máquinas. Ejecución remota de GitHub Actions. |
| Datos y modelo · 15 | `modelo/`, exportación del líder, caché y workflow Entrenamiento | Fixture simulado: MAE modelo 64,39 cm, persistencia 99,98 cm, con 943 ejemplos de entrenamiento y 433 de validación. Rechazo en empate y de modelo inválido. | Exportación autenticada, muestras reales, entrenamiento y publicación del modelo real si supera la compuerta. |
| Agente y Drive · 15 | `agente/`, Apps Script, prioridad manual, sincronización de informes | Regla determinista probada con adaptador LLM que falla. Orden, ACK y reenvío de informe con Nano y Drive simulados. Los cuatro archivos base y `informes/` están en Drive. | Despliegue del endpoint, permisos al docente, sincronización Drive real y alerta física. Medir el tiempo hasta el LED. |
| Análisis y defensa · 10 | Informe PDF, ficha, arquitectura y guion | Preguntas respondidas con parámetros y evidencia de software. | Agregar capturas, tiempos físicos y MAE real. Ensayar defensa de 15 min y grabar video. |

## Pruebas de caos de la demo

| N.º | Falla | Resultado esperado y evidencia que se debe guardar |
| --- | --- | --- |
| 1 | Retirar un Arduino según el enlace que use | Capturar panel antes/después, con la otra placa actualizando. Cronometrar hasta que la placa retirada figure fuera de línea, meta <30 s. |
| 2 | Apagar la Pi y volver a conectarla | Cronometrar desde el apagado hasta el mandato PC, meta <30 s. Mostrar distancia actual ausente con histórico y control manual. Guardar mandatos al retorno. |
| 3 | Detener y restaurar Mosquitto | Registrar secuencias y tamaño de cola. Confirmar recuperación sin huecos dentro de una sesión Arduino y sin filas duplicadas. |
| 4 | Cortar internet dejando Ethernet USB activo | Confirmar ambos paneles, medición y LED. Mostrar una alerta generada con caché, el informe pendiente y su sincronización al reponer internet. |
| 5 | Intentar publicar con identidad Uno y enviar orden vencida al Nano | Guardar PUBACK de prohibición. Por banco serie, reutilizar el formato `C` con plazo ya vencido según `ms` del Nano; guardar ACK negativo, LED apagado y estado posterior. |
| 6 | Acercar objeto según ficha | Guardar timestamps de muestra, pronóstico, publicación, ACK y video del LED. Medir latencia extremo a extremo y compararla con el horizonte. Vincular informe de Drive. |
| 7 | Hacer fallar el adaptador LLM opcional | Mostrar que la misma entrada produce la misma decisión por reglas. Usar la prueba automatizada como respaldo. |

Los tiempos de laboratorio, el modelo real y los efectos físicos quedan por registrar. La serie de prueba y el broker local cubren comportamientos de software.
