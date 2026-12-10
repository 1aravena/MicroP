# Matriz de implementación y evidencia

| Criterio | Implementación | Evidencia en esta sesión | Pendiente con la maqueta o la cuenta |
| --- | --- | --- | --- |
| Firmware · 15 | `firmware/uno/`, `firmware/nano/`, validación serie en `puente/` | Ambas placas compilan. El Nano real confirmó la orden manual, rechazó una orden vencida y reportó modo seguro en 59 s desde el cese del puente. Banco C++ cubre también ID duplicado. | Repetir el retiro físico de ambos nodos. |
| Redes y MQTT · 15 | `broker/`, cola SQLite, Last Will, ACL por rol, QoS 1 | En la maqueta, la réplica se recuperó en 8,44 s tras reiniciar Mosquitto en Windows y en 5,05 s tras reiniciarlo en la Zero 2 W. Las ventanas de 46 y 43 lecturas del Uno, y 37 y 34 del Nano, se replicaron sin saltos. La ACL se comprobó con un rechazo real. | Guardar captura en vivo de ambos ensayos para la defensa. |
| Clúster · 15 | Mandatos exclusivos del PC y liderazgo local de Pi al aislarse | En un reinicio de la Pi, el PC asumió en 15,59 s sin fallas de API observadas. Ambos paneles recuperaron los dos nodos en 117,70 s. Al detener el backend del PC, la Pi pasó a liderazgo local en 14,44 s y conservó el Uno. | Repetir con el PC apagado por completo. Validar con el docente el alcance local de la Pi aislada. |
| Backend y panel · 15 | `backend/solemne3.py`, `frontend/` y workflow Pruebas | Ambos paneles emitieron SSE con secuencias reales crecientes. La API devolvió 401 sin token y 202 con token. El Nano confirmó la orden y reportó un pulso de 4,02 s. | Evidencia en vivo del panel durante los ensayos restantes y ejecución remota de GitHub Actions. |
| Datos y modelo · 15 | `modelo/`, exportación del líder, caché y workflow Entrenamiento | Horizonte de 20 s. Los dos primeros pilotos empataron con persistencia en 0,379 cm y 1,565 cm de MAE. El tercer piloto tuvo 446 ecos válidos de 2.242 muestras y empató en 62,346 cm de MAE. La compuerta rechazó las tres versiones. | Comprobar el eco con el blanco fijo a varias distancias, repetir aproximaciones con eco estable, verificar la exportación autenticada y ejecutar Actions. |
| Agente y Drive · 15 | `agente/`, Apps Script, prioridad manual, sincronización de informes | Apps Script operativo. El PC líder leyó la política y envió un informe de integración desde su cola SQLite hasta `informes/`. Una clave inválida se rechazó. La decisión se conserva cuando el adaptador opcional simula el rechazo de una clave. | Compartir con el docente y medir el ciclo con modelo aprobado, alerta, LED e informe de una acción automática. |
| Análisis y defensa · 10 | Informe PDF, ficha, arquitectura y guion | Preguntas respondidas con parámetros y evidencia de software. | Agregar capturas, tiempos físicos y MAE real. Ensayar defensa de 15 min y grabar video. |

## Pruebas de caos de la demo

| N.º | Falla | Resultado esperado y evidencia que se debe guardar |
| --- | --- | --- |
| 1 | Retirar un Arduino según el enlace que use | En el ensayo deteniendo el puente, la Pi marcó el Nano fuera de línea en 0,36 s y el Uno siguió enviando. Repetir retirando los cables de ambos nodos por turno, meta <30 s. |
| 2 | Apagar primero la Pi y luego, como ensayo separado, el PC | Cronometrar el mandato PC con Pi apagada y el liderazgo local Pi con PC apagado, meta <30 s. Abrir el panel desde un cliente con acceso al anfitrión que queda en línea. Guardar estado del LED y mandatos al retorno. |
| 3 | Detener y restaurar Mosquitto | Registrar secuencias y tamaño de cola. Confirmar recuperación sin huecos dentro de una sesión Arduino y sin filas duplicadas. |
| 4 | Cortar internet dejando Ethernet USB activo | Confirmar ambos paneles, medición y LED. Mostrar una alerta generada con caché, el informe pendiente y su sincronización al reponer internet. |
| 5 | Intentar publicar con identidad de nodo y enviar orden vencida al Nano | En la maqueta, Mosquitto devolvió PUBACK 135 a la identidad Nano. El Nano físico devolvió `ok:false` por puerto serie ante una orden vencida. El LED permaneció apagado. |
| 6 | Acercar objeto según ficha | Guardar timestamps de muestra, pronóstico, publicación, ACK y video del LED. Medir latencia extremo a extremo y compararla con el horizonte. Vincular informe de Drive. |
| 7 | Simular rechazo de credencial del adaptador LLM opcional | Ejecutar `python -m pytest -q backend/tests/test_s3.py -k llm`. La aplicación desplegada usa reglas sin una clave de LLM. Confirmar con el docente que acepta esta evidencia para la prueba. |

Para cerrar la entrega falta integrar evidencia de caos y de acción física al informe, confirmar los parámetros y la ficha con el docente, verificar acceso docente a GitHub y Drive, grabar el video y etiquetar el commit de demostración como `v1.0`.
