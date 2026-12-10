# Instalación y operación · Solemne 3

## Preparación

- Python 3.12 recomendado en PC y Raspberry, Mosquitto 2.0.21 o posterior y Arduino CLI o IDE. El workflow de Linux usa Debian Trixie, la misma base recomendada para USB Gadget en la Pi. Instalar dependencias antes de probar sin internet. Si la Pi aún no tiene salida, descargar ruedas para su arquitectura desde un equipo con acceso y transferirlas por USB.
- Compilar y cargar `firmware/uno/uno.ino` para `arduino:avr:uno` y `firmware/nano/nano.ino` para `arduino:mbed_nano:nano33ble`. Usar los pines de [la ficha](ficha.md) y la adaptación de nivel del montaje. Para flashear Uno aislar temporalmente los periféricos del UART D0/D1 según el montaje. Identificar el puerto del Nano después de cargar el sketch.
- Mantener el reloj UTC del PC sincronizado antes de cortar internet. El backend de la Pi corrige su referencia de hora con la respuesta autenticada del PC por la LAN USB, incluso cuando el PC no concede el mandato. Esto no modifica el reloj del sistema de la Pi. Si arranca aislada, usa su hora local hasta volver a contactar el PC. Respaldar los datos SQLite antes de sustituir un equipo.
- Copiar `.env.example` a `.env` en cada máquina. El repositorio ignora `.env`, `broker/local/` y `data/`.

## Enlace USB Pi ↔ PC

Usar el puerto USB de datos de la Zero 2 W. Habilitar USB Gadget siguiendo la sección de red USB de [la integración anterior](integracion-final.md#red-por-usb-hacia-windows). Dar direcciones privadas en la misma subred al adaptador de Windows y a la interfaz `usb0` de la Pi. La configuración de ejemplo usa Windows `192.168.137.1` y Pi `192.168.137.2`, máscara /24. Confirmar las IP con `ipconfig` e `ip addr`; ajustarlas en `PC_USB_IP`, `PC_URL` y `PI_URL` en ambos hosts. Permitir TCP 1883 y 8001 en Windows para esa interfaz/subred, y TCP 8001 en la Pi para la misma red. Mantener el puerto MQTT de la Pi en loopback. Evitar publicar estos puertos hacia internet.

En el perfil USB Gadget compartido, la Pi usa `10.12.194.1/28`. En la maqueta se asignó `10.12.194.6/28` de forma fija al adaptador RNDIS de Windows, sin puerta de enlace en ese adaptador. Así, el bridge y la API del PC conservan su destino cuando la Pi reinicia y Windows vuelve a detectar la interfaz.

Para la nube desde la Pi, habilitar Conexión compartida a Internet de Windows (ICS) hacia el adaptador USB. Revisar las IP después del cambio. Configurar en Pi gateway hacia el PC y DNS cuando use ICS. Si la Pi queda sin salida, arrancar el backend PC con `PREFER_PC=1` para que tome las funciones de nube. Mantener el broker y el backend Pi activos para conservar distancia. Para volver a preferir la Pi usar `PREFER_PC=0`; el árbitro pone en cuarentena el mandato anterior al reiniciar.

En prueba de relevo, abrir `/api/estado` y registrar `lider`, `liderazgo_local` y los nodos vigentes. Tras 15 s sin contacto con el PC, la Pi se indica como líder local y mantiene su panel y su nodo. El LED y la sincronización requieren el PC. Para confirmar el panel con el PC apagado, abrirlo desde la propia Pi o desde otro equipo con un camino de red hacia ella.

## Raspberry Pi

Asegurar que `/dev/serial0` apunta al UART GPIO y deshabilitar la consola serie. Ver configuración de UART en la [guía anterior](integracion-final.md). Dar acceso al usuario local mediante el grupo de puerto serie de la distribución, normalmente `dialout`. En `.env` usar `MICRO_HOST=pi` y `SERIAL_PORT=/dev/serial0`.

```sh
sudo apt install mosquitto mosquitto-clients python3-venv
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-s3.txt
.venv/bin/python -m broker.generar
(cd broker/local && mosquitto -c mosquitto.conf)
```

En otra terminal, desde la raíz del repositorio:

```sh
.venv/bin/python -m backend.solemne3 --host 0.0.0.0
```

Si el servicio estándar de Mosquitto ya ocupa ese puerto, detenerlo antes de lanzar esta configuración o usar un puerto definido por el equipo. Arrancar Mosquitto con directorio de trabajo `broker/local` para que encuentre `acl`, `passwd` y la persistencia. Usar una sola instancia del backend por equipo y base.

Si la distribución confina Mosquitto y el broker indica que no puede abrir el archivo del repositorio, usar el directorio de configuración permitido por el paquete. En el paquete Debian/Ubuntu, instalar una copia privada de `mosquitto.conf`, `acl` y `passwd` bajo `/etc/mosquitto/`, usar rutas absolutas para `acl_file` y `password_file`, y usar `/var/lib/mosquitto/` para `persistence_location`. Mantener el archivo de contraseñas accesible solo para la cuenta que ejecuta el broker.

## PC Windows

Para trasladar la demo, instala el backend de `main` en el otro PC y carga `firmware/nano/nano.ino` en el Nano si aún tiene el firmware anterior. Configura el `.env` y las credenciales del broker por un canal privado. Antes de ensayar, comprueba que el panel muestre al PC como líder, al Uno y al Nano vigentes y una predicción con el modelo publicado.

En `.env` usar `MICRO_HOST=pc` y el `SERIAL_PORT` correspondiente, por ejemplo `COM5`. Identificarlo con el Administrador de dispositivos o `python -m serial.tools.list_ports`. Instalar Mosquitto x64 desde Eclipse. Si los binarios no están en PATH, usar su ruta completa.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-s3.txt
.venv\Scripts\python.exe -m broker.generar --mosquitto-passwd 'C:\Program Files\mosquitto\mosquitto_passwd.exe'
Push-Location broker/local
& 'C:\Program Files\mosquitto\mosquitto.exe' -c mosquitto.conf
Pop-Location
```

En otra terminal, desde la raíz del repositorio:

```powershell
.venv\Scripts\python.exe -m backend.solemne3 --host 0.0.0.0
```

Abrir `http://127.0.0.1:8001/` en PC o `http://192.168.137.2:8001/` para el panel de la Pi. Usar el token manual y confirmar la acción en el panel. El resultado HTTP 202 indica publicación, el estado MQTT del Nano confirma aplicación. El diagnóstico anterior puede ejecutarse por separado mediante `python -m backend` y los sketches anteriores, con su propia base y sin competir por el puerto.

Para escuchar solo en el propio equipo y en Ethernet USB, repetir `--host` con `127.0.0.1` y la IP de ese equipo en el enlace. El panel local permanece accesible por `127.0.0.1` si se interrumpe el enlace USB mientras el backend está en ejecución.

Para recuperar el servicio tras un arranque, instalar las [unidades de usuario de ejemplo](../scripts/systemd/) en `~/.config/systemd/user/` de la Pi, ajustando la ruta del repositorio. Habilitar `microp-broker` y `microp-backend` con `systemctl --user enable --now microp-broker microp-backend`. Usar `loginctl enable-linger` para el usuario si debe arrancar sin sesión. En Windows, crear dos tareas con disparador al iniciar el sistema, ejecutadas con la cuenta del montaje y reinicio si fallan. Usar `broker/local` como directorio inicial del broker y la raíz del repositorio para el backend. Ejecutar primero la prueba en primer plano para confirmar puertos y permisos.

## Credenciales y servicios externos

Generar contraseñas independientes con un gestor o `python -c "import secrets; print(secrets.token_urlsafe(32))"` en una terminal privada. Usar el mismo `CLUSTER_KEY`, `MANUAL_TOKEN`, `LOCAL_AGENT_TOKEN` y `MQTT_BRIDGE_PASSWORD` en PC y Pi. Cada broker usa sus propios secretos de nodo `MQTT_NODE_PASSWORD`, `MQTT_BACKEND_PASSWORD` y `MQTT_AGENT_PASSWORD`. El generador crea un archivo de contraseñas hash y configura la contraseña de bridge en la configuración privada de Pi. Mantener permisos de archivo restringidos.

- Hugging Face: dataset `aravena/microp` del equipo. Configurar `HF_DATASET` y token limitado a ese repositorio. Actions usa `vars.HF_DATASET`, `vars.HORIZON_S`, `vars.TEAM` y `secrets.HF_TOKEN`. Ejecutar «Entrenamiento con compuerta» después de reunir datos reales. Solo el modelo que gana se instala. La descarga conserva la última versión válida si falla una actualización.
- Drive: en un proyecto Apps Script de la cuenta dueña, copiar `agente/Code.gs`. Configurar propiedades `FOLDER_ID` y `DRIVE_KEY`; desplegar como aplicación web que ejecuta el dueño y permite invocaciones de «Cualquier persona». El script exige la clave y opera solo sobre la carpeta configurada. Guardar URL `/exec` y clave como `DRIVE_URL` y `DRIVE_KEY` en los entornos y GitHub Secrets. Inicializar con `python -m agente.agente inicializar-drive`. Compartir la carpeta `Agente_eqC` con el docente como lector.
- Agente local: `python -m agente.agente local --intervalo 2`. Lee el backend PC y este reenvía al líder cuando corresponde. El líder también evalúa reglas con su modelo y su política en caché. Actions usa el último dataset publicado y rechaza propuestas si la lectura caducó. La exportación de diez minutos y la vigencia de ocho segundos hacen necesario coordinar el arranque del flujo remoto con una exportación reciente para mostrar una acción. El modo local permite la demostración con datos vivos.
- Los plazos dentro del Nano se expresan en su propio reloj `millis()`. El puente traduce `expira` usando una muestra reciente del reloj del Nano y un margen. Para probar descarte por expiración en banco, detener solo el puente local, conectar el monitor al Nano, leer un valor `ms` recién reportado y usar ese pasado como argumento de vencimiento de `C id ticket plazo_ms duracion_ms accion`. `ticket` debe ser mayor al mayor ya aceptado y `accion` es 1 para encender o 0 para apagar. El Nano devuelve JSON con `ok:false`.

## Pruebas reproducibles

```text
python -m pip install -r requirements-s3.txt -r requirements-dev.txt -r requirements-ml.txt
python -m pytest -q backend/tests
npm test
python -m modelo.simular
python -m modelo.entrenar --input data/simuladas.jsonl --simulado
```

El test de broker busca `mosquitto` y `mosquitto_passwd` o las rutas en `MOSQUITTO_BIN` y `MOSQUITTO_PASSWD_BIN`. Usa archivos temporales, dos puertos locales y contraseñas efímeras. El dataset de prueba queda en `data/`. En modo `ALLOW_SIMULATED=1`, los modelos simulados quedan aislados y el agente no acciona hardware.

Referencias de operación: [Mosquitto](https://www.mosquitto.org/man/mosquitto-conf-5.html), [Apps Script](https://developers.google.com/apps-script/concepts/deployments) y [Hugging Face Hub](https://huggingface.co/docs/huggingface_hub/).
