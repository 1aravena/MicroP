# MicroP · Solemne 3 · Grupo C

Monitor de aproximación a un acceso de maqueta. El Uno mide distancia y sonido y se conecta por UART a la Raspberry Pi Zero 2 W. El Nano mide PIR y radar, controla el LED integrado y se conecta al PC por USB. Dos brokers Mosquitto comparten telemetría en Ethernet sobre USB Gadget. Ambos equipos sirven FastAPI, SQLite y un panel local. La Pi lidera habitualmente con un mandato arbitrado por el PC.

1. Preparar los firmwares, el enlace USB, Mosquitto y ambos backends con la [guía de instalación](docs/instalacion-s3.md).
2. Abrir el panel en el puerto 8001 de la máquina correspondiente. Usar `python -m backend.solemne3` desde la raíz del repositorio.
3. Verificar lecturas y orden manual. Entrenar con datos reales y habilitar Drive para el ciclo predictivo de la demo.

La [ficha](docs/ficha.md) contiene el cableado y la calibración provisional. El [diagrama](docs/arquitectura.md) explica la autoridad durante fallas. La [guía para retomar desde el notebook](docs/retomar-en-notebook.md), la [matriz de evidencia](docs/matriz.md), el [informe técnico](docs/informe-tecnico.pdf) y el [guion de respaldo](docs/video-respaldo.md) acompañan la entrega.

## Tópicos MQTT

Todos los tópicos usan QoS 1. Sustituir `eqC` por `TEAM`. Los permisos y el bridge se generan con `python -m broker.generar`.

| Tópico bajo `micro/eqC/` | Publica | Retenido |
| --- | --- | --- |
| `nodo/{uno,nano}/telemetria` | Puente del nodo | No |
| `nodo/{uno,nano}/estado` | Puente del nodo y Last Will | Sí |
| `nodo/{uno,nano}/acuse` | Backend del otro equipo tras guardar la lectura | No |
| `cluster/lider` | Backend líder cada 5 s | Sí, el backend descarta latidos de más de 15 s |
| `actuador/led/cmd` | Backend para manual, agente líder para automática | No |
| `actuador/led/estado` | Puente Nano | Último estado sí, acuses no |
| `agente/decision` | Agente vía líder | No |
| `cluster/modelo` | Backend líder, réplica de caché al respaldo | Sí |

## API local

`GET /api/lecturas?nodo=&desde=`, `GET /api/estado`, `GET /api/decisiones`, `POST /api/actuador/led`, `GET /api/stream` (SSE) y `GET /api/salud`.

El POST manual requiere `Authorization: Bearer …`, `id`, `accion`, `duracion_s` y `confirmar: true`. Las claves se configuran mediante el [.env de ejemplo](.env.example) y GitHub Secrets. El panel funciona sin CDN ni cuentas externas. Sin internet, las reglas usan las políticas y el modelo previamente validados en caché.

El modelo compara MAE contra persistencia en un corte temporal. Los datos simulados solo se usan para probar el flujo. Las pruebas locales y los flujos de Actions aparecen en la [guía de instalación](docs/instalacion-s3.md). Usamos Codex para implementar, depurar y documentar esta versión.

<details>
<summary>Documentación de Solemne 2 y diagnóstico anterior</summary>

## Detección y seguridad de acceso · Solemne 2

Sistema de adquisicion, ensayos, autorizacion e inferencia para **Uno R3 maestro, Nano 33 BLE esclavo y Raspberry Pi Zero 2 W**. El Uno coordina al Nano por UART D2/D3 y enlaza por GPIO con Raspberry. El PC abre el panel mediante red USB. Se conserva el diagnostico USB independiente de etapas anteriores.

## Montaje final: comenzar aqui

La [guia de integracion final](docs/integracion-final.md) contiene cableado, firmwares de las placas reales, preparacion de UART y red USB, instalacion y pauta fisica. En Raspberry, desde MicroP y despues de preparar su entorno:

```sh
.venv/bin/python -m backend.doctor --config backend/config.raspberry.json
sh scripts/run-raspberry.sh
```

Abrir en PC `http://HOSTNAME_O_IP_DE_RASPBERRY:8001/` y pulsar **Conectar maestro y esclavo**. El panel muestra en que equipo corre Python y donde esta SQLite. Python, almacenamiento e inferencia corren en Raspberry; el entrenamiento corre en PC. Los comandos Windows de las secciones siguientes son para diagnostico/pruebas locales: guardan en el PC.

Raspberry-Uno utiliza 115200, 8N1; Uno-Nano utiliza 9600, 8N1 con consultas del maestro. El Nano 33 BLE usa Serial1 para los pines UART. **El software no sustituye la validacion electrica ni fisica.** Dataset real, modelo entrenado real y demostracion siguen pendientes.

La pagina de diagnostico conecta los Arduino por USB al **PC donde esta abierto el navegador**. El backend Python recibe las placas y guarda en SQLite. El panel permite consultar sensores, organizar ensayos, autorizar solicitudes de maqueta mediante PIN y ejecutar inferencia ML independiente. El montaje, dataset y modelo real evaluado siguen pendientes.

## Backend Raspberry

La Zero 2 W ejecuta Python, pySerial, FastAPI y SQLite, con arranque manual en el puerto 8001. Controla cada placa por API, conserva capturas e incidencias tras reiniciar y exporta CSV. El panel remoto se sirve en la entrada del backend; la pagina USB permanece independiente.

Ver la [guia de instalacion, API, pruebas y validacion pendiente](docs/raspberry-backend.md). Punto de entrada: `python -m backend`, desde la raiz del repositorio y usando su entorno virtual. No conecta ni inicia capturas automaticamente. La instalacion en la Raspberry y las comprobaciones con hardware real permanecen pendientes.

## Panel web Raspberry

Iniciar el backend y abrir `http://127.0.0.1:8001/` para comprobarlo en el PC. En Raspberry usar `.venv/bin/python -m backend --host 0.0.0.0` y abrir `http://IP_DE_LA_RASPBERRY:8001/` desde el PC de la misma red. La pagina y la API se sirven juntas, sin otro servidor de frontend.

Incluye seleccion de puertos, controles independientes, configuracion, lecturas y graficos de hasta 300 filas recientes por placa, capturas paginadas y descarga completa de CSV. Cerrar el navegador no detiene ni duplica capturas. No incluye login: se utiliza en la red local de confianza.

Ver la [guia del panel, contrato de consultas y validacion](docs/panel-web.md). `index.html` conserva el diagnostico USB directo mediante localhost del PC o HTTPS, con su funcionamiento anterior. Las pruebas de software y las pruebas fisicas mantienen estados separados.

La portada de GitHub Pages incluye **Abrir panel de ensayos** y **Acceso y ML**. Pages permite ver la interfaz; para operar placas y sesiones hay que abrir el panel servido por Python en el PC o Raspberry. La version estatica muestra ese aviso y no intenta consultar una API inexistente en GitHub.

## Ensayos y dataset

La seccion **Ensayos y dataset** permite crear sesiones de entrenamiento o prueba, coordinar ambas placas, confirmar humanamente uno de cuatro escenarios y obtener ventanas de diez segundos con diez caracteristicas y validacion de calidad. Las sesiones cerradas se exportan con CSV, fuentes, exclusiones, diccionario, configuraciones, versiones y hashes. Las metas son 200 observaciones reales de entrenamiento y 100 de prueba; los datos simulados no cuentan.

Ver la [guia de uso, API y procedimiento de recoleccion](docs/ensayos-dataset.md). SQLite usa ahora esquema 3, con respaldo previo y migracion transaccional desde versiones 1/2. Reiniciar el backend para usar esta version. El piloto fisico y el dataset real aun no se han recolectado.

## Acceso, fallas y Machine Learning

La seccion **Acceso y ML** utiliza un PIN de demostracion y el LED integrado del Nano. Requiere ambas capturas sanas, conserva intentos e incidencias y se coordina con el modo de recoleccion. ML clasifica ventanas de sensores; nunca concede acceso por si solo. El panel continua destinado a la red local sin login de usuarios, con credenciales exclusivas de maqueta.

Configurar el PIN con entrada oculta, desde MicroP, y reiniciar despues el servidor:

```powershell
.\.venv\Scripts\python.exe -m backend.credentials
.\.venv\Scripts\python.exe -m backend
```

Abrir `http://127.0.0.1:8001/#acceso`. No existe PIN predeterminado. Ver la [guia de autorizacion y fallas](docs/acceso-y-fallas.md).

La [guia de Machine Learning](docs/machine-learning.md) explica entrenamiento/evaluacion en PC, separacion por sesiones y exportacion JSON para inferencia sin scikit-learn en Raspberry. Las herramientas estan comprobadas con fixtures, pero todavia faltan datos reales, un modelo real evaluado y la demostracion fisica. Los modelos simulados no se admiten en el servidor normal.

## Placas y montaje

| Rol | Sensores | Sketch nuevo | Dependencias |
| --- | --- | --- | --- |
| UNO | HC-SR04, BH1750 y salida digital del modulo de sonido | `arduino/uno/uno.ino` | Core de placa, Wire, BH1750 de Christopher Laws |
| NANO | HC-SR501 y RCWL-0516 | `arduino/nano/nano.ino` | Core de placa |

Modelos confirmados: Uno R3, Nano 33 BLE y Raspberry Zero 2 W. Nano TX llega a D2 del Uno y Nano RX a D3. El enlace hacia Raspberry usa GPIO14/15 y tierra comun, con adaptacion de senal. Pinout de sensores, tensiones de los modulos y polaridad de sonido **pendientes de validacion fisica**. El repositorio anterior utiliza un LM393 digital; eso no confirma el modulo fisico actual.

La pagina propone Uno: Trigger D4, Echo D5, sonido DO D8; Nano: PIR D6 y radar D7. **Son sugerencias editables, no conexiones verificadas.** BH1750 utiliza SDA/SCL del bus I2C de la placa real; los pines A4/A5 del Uno clasico no se presentan como universales. Completar la [pauta de inventario y pruebas fisicas](docs/validacion-hardware.md) antes de declarar el montaje validado.

## Estructura y decisiones

- `arduino/uno/` y `arduino/nano/`: dos sketches especificos; no inicializan sensores del otro rol. No requieren una biblioteca propia del proyecto.
- `js/protocol.js`: contrato de mensajes, configuracion, validacion y CSV.
- `js/serial.js`: una conexion Web Serial por placa, con aislamiento de comandos y errores.
- `js/board.js`: estado y capturas por placa; no depende del DOM y recibe el transporte por inyeccion.
- `js/app.js`: controles, lecturas y exportaciones USB.
- `js/panel.js`, `js/remote-panel.js` y `js/api-client.js`: vista y control remoto mediante la API.
- `js/sensor-ui.js`: tarjetas y tema compartidos.
- `js/experiments.js` y `js/experiments-view.js`: sesiones, ensayos, revision humana y exportacion en el panel.
- `backend/experiments.py`, `experiment_store.py`, `dataset.py`, `migrations.py`: coordinacion, persistencia, caracteristicas y migracion SQLite.
- `backend/access.py`, `credentials.py`, `ml_runtime.py`, `monitoring.py`: autorizacion, hash privado, inferencia ligera y supervision.
- `backend/gateway.py`, `arduino/uno/gateway.h`, `arduino/nano/slave.h`: pasarela correlacionada, maestro y esclavo UART; conservan origen y protocolo de muestras.
- `backend/config.raspberry.json`, `backend/doctor.py`, `scripts/run-raspberry.sh`: configuracion final, diagnostico de solo lectura y arranque en Raspberry.
- `ml/` y `requirements-ml.txt`: entrenamiento/evaluacion offline en PC; entorno separado `.venv-ml/`.
- `js/access.js` y `access-view.js`: estado y presentacion del modo de acceso y ML.
- `panel.html`: entrada remota servida por el backend, sin Web Serial.
- `js/charts.js`: graficos separados por origen; tiempo relativo en USB y fecha/hora de recepcion en el panel Raspberry.
- `tests/`: pruebas automatizadas y perifericos simulados exclusivos de prueba.
- `backend/`: protocolo Python, transporte serial, trabajadores independientes, SQLite y API.
- `requirements.txt` y `requirements-dev.txt`: dependencias fijadas del backend y sus pruebas.
- `docs/`: especificacion de protocolo y pauta fisica pendiente.

El firmware integrado anterior y los cinco programas individuales se conservan en `arduino/integrado/` y `arduino/individuales/` como referencia. **La pagina nueva requiere los firmwares nuevos con protocolo 2**; ya no controla el montaje anterior de cinco sensores en un solo Uno. `NewPing` sigue siendo dependencia de la prueba individual antigua del HC-SR04, no de los firmwares nuevos.

## Preparar los equipos y abrir la pagina

1. Confirmar el modelo exacto de cada placa, alimentacion, niveles logicos y cableado. No manipular conexiones energizadas de forma insegura.
2. En Arduino IDE, instalar el paquete de cada placa y `BH1750` de Christopher Laws desde el gestor de bibliotecas. Wire forma parte del core compatible.
3. Compilar y cargar `arduino/uno/uno.ino` en la placa que tiene distancia, luz y sonido; cargar `arduino/nano/nano.ino` en la que tiene PIR y radar. Seleccionar los modelos y puertos reales. Registrar consumo de memoria y versiones.
4. Cerrar los Monitores Serial y otras aplicaciones que ocupen los puertos.
5. Abrir una terminal en la raiz de este repositorio y ejecutar:

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

6. Abrir `http://127.0.0.1:8000` en Chrome de escritorio. No abrir el HTML directamente. En sistemas que utilizan el comando `python3`, reemplazar `python` por `python3`.

La pagina tambien puede servirse por HTTPS, por ejemplo con GitHub Pages. En ese caso sigue leyendo los Arduino conectados al equipo de quien la abre: **no accede a los USB de otro computador ni envia las mediciones a GitHub**. Web Serial requiere un contexto seguro y permiso del usuario para cada puerto.

## Procedimiento de uso

1. Pulsar **Conectar UNO**, seleccionar su puerto y esperar la identificacion. Repetir con NANO si se probaran ambos. Se puede utilizar una sola placa.
2. Revisar los pines en las tarjetas de sus sensores y seleccionar cuales estaran activos. Los sensores solo pueden pertenecer a su rol. Un numero de pin puede repetirse en placas distintas.
3. Pulsar **Aplicar configuracion** de cada placa y comprobar la confirmacion. Si falta el BH1750 y esta activo, la configuracion se rechaza; revisar el cableado o desactivarlo explicitamente para una prueba parcial.
4. Pulsar **Iniciar captura** en cada placa que se quiera probar. Cada START confirmado crea una captura identificable, secuencia nueva y reloj relativo nuevo.
5. Observar lecturas y graficos. Los pines quedan bloqueados durante la captura; los interruptores permiten activar/desactivar sensores con ACK confirmado.
6. Pulsar **Detener** para cambiar pines y volver a configurar. Las capturas anteriores se conservan para exportacion. Cada grafico muestra solo la captura actual de la placa que le corresponde.
7. Descargar **mediciones CSV** e **incidencias CSV** antes de recargar o cerrar la pestaña. El registro visible muestra las ultimas 15 incidencias; su descarga incluye todas.
8. Ante desconexion, reinicio o comando sin respuesta, revisar el estado, reconectar si corresponde y aplicar configuracion nuevamente. La otra placa continua de forma independiente.

Se marca ausencia de datos recientes despues de 3,5 segundos sin muestras durante una captura, incluso si todavia no llego la primera. Las lecturas antiguas permanecen en el historial, pero no se muestran como lectura actual de una placa desconectada o detenida.

El diagnostico USB activa DTR/RTS y espera el aviso `@READY` hasta 3,5 segundos antes de identificar la placa con `INFO`. Reutiliza un puerto previamente autorizado solo cuando hay un unico candidato del modelo elegido que no este ocupado por otra conexion; en los demas casos abre el selector. Un timeout indica el comando pendiente y las ultimas lineas recibidas para detectar un firmware incompatible. Si el puerto esta ocupado, cierra el Monitor Serial, el Serial Plotter y otras paginas que usen esa placa antes de reconectar.

## Que representan los datos

La adquisicion es instantanea, aproximadamente una muestra por segundo y por placa, sin generar filas artificiales para recuperar intervalos perdidos.

- Distancia: cm entre 2 y 400; sin eco valido es NA, nunca cero centimetros.
- Luz: lux segun BH1750; un error no elimina el resto de la fila del Uno.
- PIR/radar: estados digitales de los modulos; respetar calentamiento, retencion y ajustes fisicos.
- Sonido: nivel DO bruto 0/1. Verificar su polaridad. No representa dB, volumen ni cantidad total de eventos. A 1 Hz pueden perderse pulsos breves.
- NA: sensor ajeno al rol, desactivado o lectura invalida. La pagina distingue esos estados mediante el origen y la configuracion confirmada. Las incidencias registran lecturas faltantes y errores.

No se inventan datos si falta una placa ni se completa una fila con valores anteriores de otra. Las pruebas automatizadas usan mensajes ilustrativos y **no alimentan la pagina de produccion**. Los contadores indican filas recibidas; no certifican observaciones de prueba ML ni un dataset etiquetado.

## Protocolo y archivos CSV

Los firmwares usan 115200 baudios. El navegador identifica version/rol con INFO, confirma STOP y solicita CONFIG antes de START. [Contrato completo, comandos, ejemplos y recuperacion](docs/protocolo-v2.md).

Mensaje emitido por la placa:

```text
origen,secuencia,tiempo_ms,distancia_cm,pir_estado,radar_estado,lux,sonido_estado
```

Cabecera del CSV descargado:

```text
fecha_hora_recepcion,captura_id,origen,secuencia,tiempo_ms,distancia_cm,pir_estado,radar_estado,lux,sonido_estado
```

`fecha_hora_recepcion` es UTC del PC receptor; `captura_id` identifica cada START confirmado. `tiempo_ms` mantiene el reloj original de la placa. Los graficos usan otro tiempo interno, monotono y comun de recepcion del PC, para no aparentar sincronizacion entre relojes Arduino.

CSV de incidencias: `fecha_hora,origen,tipo,descripcion`. Incluye configuraciones confirmadas, controles, errores, reinicios y saltos de secuencia. **En el diagnostico USB los datos viven en memoria hasta descargarlos**. El backend, por separado, guarda automaticamente en SQLite del equipo donde se ejecuta.

## Pruebas del diagnostico USB

Requiere Node.js 20 o posterior. No hay dependencias npm de ejecucion ni es necesario `npm install`.

```powershell
npm test
```

Las pruebas cubren validacion y parsing, transporte fragmentado, timeout, identificacion, doble asignacion de puerto, ACK de ENABLE, reinicios, capturas sucesivas, errores parciales, exportacion y graficos por origen.

Si se encuentra `g++` (o el compilador indicado en `CXX`), tambien se compilan y ejecutan los dos sketches **en modo nativo con dobles de Arduino, Wire y BH1750** para comprobar comportamiento del parser y adquisicion. Si no esta disponible, esas dos pruebas se omiten explicitamente. Estas pruebas no compilan el core real ni miden flash/RAM de las placas.

La interfaz se comprobo adicionalmente en Chrome de escritorio y vista movil, incluyendo dos puertos simulados, capturas independientes, desactivacion de un sensor, desconexion aislada y descarga. Esa comprobacion usa fixtures, no hardware real.

## Estado del diagnostico USB

- [x] Inventario de lo conocido y tabla de cableado pendiente.
- [x] Protocolo 2 documentado y ejemplos de prueba identificados.
- [x] Dos firmwares y manejo de lecturas parciales.
- [x] Transporte/controladores independientes y pruebas automatizadas.
- [x] Pagina para Uno, Nano o ambas placas; graficos y temas.
- [x] Exportacion de capturas e incidencias con origen y tiempos.
- [ ] Confirmar modelos, cableado y polaridad del sonido con los equipos.
- [ ] Compilar usando los cores de los modelos reales y registrar memoria/versiones.
- [ ] Completar y adjuntar evidencias de la pauta fisica.

La validacion fisica de Uno/Nano permanece pendiente hasta completar esos puntos. Acceso y herramientas ML estan implementados como software; la recoleccion, entrenamiento real y demostracion fisica siguen pendientes. La pagina USB conserva su funcionamiento independiente.

## Fuentes tecnicas

- [Arduino: estructura de sketches](https://docs.arduino.cc/arduino-cli/sketch-specification/).
- [Chrome: Web Serial](https://developer.chrome.com/docs/capabilities/serial).
- [Biblioteca BH1750 de Christopher Laws](https://github.com/claws/BH1750).
- [Hoja de datos HC-SR04 de ElecFreaks](https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf).
- [HC-SR501: documentacion Joy-IT](https://joy-it.net/en/products/SEN-HC-SR501).
- [RCWL-0516: documentacion Arduino](https://store.arduino.cc/products/microwave-motion-radar).

Utilizar estas fuentes como referencia del componente y contrastarlas con el modelo y modulo realmente instalado.

</details>
