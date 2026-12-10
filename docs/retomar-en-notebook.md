# Retomar la Solemne 3 en el notebook de pruebas

## 1. Obtener la versión que se va a probar

Para un checkout nuevo en Windows:

```powershell
git clone --branch codex/solemne-3 https://github.com/1aravena/MicroP.git
Set-Location MicroP
git rev-parse HEAD
```

Si ya tienes un checkout limpio, usa `git fetch origin` y `git switch --track origin/codex/solemne-3`. Si la rama local ya existe, selecciónala y actualízala con `git pull --ff-only`. Guarda el SHA completo al comienzo de cada tanda de pruebas. Usa ese mismo commit en la Raspberry, salvo un cambio documentado en el resultado.

## 2. Levantar la maqueta

1. Instala Python 3.12, Mosquitto 2.0.21 o posterior y Arduino CLI o Arduino IDE. Copia `.env.example` a `.env` en ambos equipos y sigue la [instalación para Windows y Raspberry](instalacion-s3.md). `.env` es local a cada equipo y se queda fuera de Git.
2. Compila y carga los sketches de `firmware/`. En el notebook ejecuta `.venv\Scripts\python.exe -m serial.tools.list_ports` con el Nano conectado y configura ese COM en `SERIAL_PORT`. En Raspberry usa el UART GPIO con la adaptación de niveles de la [ficha](ficha.md).
3. Conecta el puerto USB de datos de la Pi al notebook. Comprueba las IP de Ethernet USB y sincroniza ambos relojes antes de cortar internet. Actualiza `PC_URL` y `PI_URL` si cambian las direcciones de ejemplo.
4. Arranca Mosquitto y FastAPI en ambos hosts. Abre el [panel del PC](http://127.0.0.1:8001/) y abre el de la Pi usando su IP en el puerto 8001. Comprueba `/api/salud`, una lectura actual de cada placa, el LED desde la orden manual y el líder inicial. Si la Pi carece de salida por ICS, documenta el resultado y habilita `PREFER_PC=1` para la prueba de nube.

## 3. Activar los servicios para la prueba completa

- **Hugging Face.** Carga `HF_TOKEN` con permiso de escritura limitado a `aravena/microp` y confirma una exportación real del líder. En GitHub añade `HF_DATASET`, `TEAM` y `HORIZON_S` como variables, y `HF_TOKEN` como secreto. Los workflows manuales quedan habilitados en GitHub cuando sus archivos estén en la rama por defecto. Reúne varias secuencias reales de aproximación y reposo antes de ejecutar «Entrenamiento con compuerta». Guarda los MAE de cada ejecución, aun si hay empate o rechazo.
- **Google Drive.** En `Agente_eqC`, comprueba los cuatro archivos y `informes/`. Despliega el [Apps Script](../agente/Code.gs) desde la cuenta dueña siguiendo la guía. En los anfitriones y GitHub Secrets configura `DRIVE_URL` y `DRIVE_KEY`. Desde un entorno con acceso ejecuta `python -m agente.agente inicializar-drive` para verificar/inicializar la carpeta. Comparte como lector con el correo oficial del docente cuando esté confirmado.
- **Primer ciclo real.** Confirma en el panel que se instaló un modelo aprobado y que ambos nodos reportan datos vigentes. Espera que caduque cualquier prioridad manual antes de probar la alerta automática. Inicia la aproximación empleando la regla local `python -m agente.agente local --intervalo 2`. Guarda hora de predicción, orden, ACK y video del LED. Ajusta `HORIZON_S` y la política solo con medidas reales. Si el horizonte cambia, repite el entrenamiento.

## 4. Cerrar las pruebas y etiquetar

Ejecuta las siete filas de la [matriz de caos](matriz.md) y guarda la evidencia con un nombre que incluya fecha, SHA y número de prueba. En Windows puedes sacar una instantánea sin incluir credenciales:

```powershell
New-Item -ItemType Directory -Force data/evidencias | Out-Null
git rev-parse HEAD | Set-Content data/evidencias/commit.txt
Invoke-RestMethod http://127.0.0.1:8001/api/estado |
  ConvertTo-Json -Depth 8 | Set-Content data/evidencias/estado.json
```

| Prueba | Resultado y evidencia a adjuntar al PR |
| --- | --- |
| 1 · Arduino retirado | Tiempo a fuera de línea por placa, captura del nodo sano. |
| 2 · Líder apagado y recuperado | Tiempo al mandato PC con Pi apagada y al liderazgo local Pi con PC apagado. Registrar panel accesible, alcance, órdenes y mandato al regreso. |
| 3 · Mosquitto detenido | Secuencias antes y después, verificación de huecos y duplicados dentro de la misma sesión. |
| 4 · Internet cortado | Evidencia de control local y de un informe que se sincronizó al recuperar salida. |
| 5 · ACL y expiración | PUBACK de rechazo y ACK del Nano para una orden vencida en el banco serie. |
| 6 · Aproximación | MAE real, versión de modelo, latencia predicción→LED y enlace de informe autorizado. |
| 7 · LLM indisponible | Resultado de la prueba de reglas del mismo commit y captura si se demuestra en vivo. |

Completa el [informe técnico editable](informe-tecnico.md) con capturas o enlaces aptos para el repositorio y actualiza su PDF manteniendo un máximo de seis páginas. Confirma el SHA probado, graba el [video de respaldo](video-respaldo.md) y etiqueta el commit aprobado como `v1.0` después de que el equipo valide la versión de demostración. En el PR basta documentar el estado y los enlaces compartibles. Conserva los tokens, las IP reales fuera del laboratorio y los archivos de montaje privados en sus entornos de uso.
