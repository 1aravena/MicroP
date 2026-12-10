# Arquitectura implementada

```mermaid
flowchart LR
    U["Uno R3 · HC-SR04 D4/D5 y sonido D6"] -->|"UART GPIO 115200 · niveles adaptados"| RP
    N["Nano 33 BLE · PIR D6, radar D7 y LED"] <-->|"USB CDC 115200 · lecturas, órdenes y ACK"| PC
    subgraph PI["Raspberry Pi Zero 2 W"]
      RP["Puente Uno"] --> PB["Mosquitto Pi"]
      PB --> PA["FastAPI y SQLite Pi"]
      PA --> PP["Panel y caché"]
    end
    subgraph WIN["PC Windows"]
      PC["Puente Nano"] <--> WB["Mosquitto PC"]
      WB --> WA["FastAPI, SQLite y árbitro PC"]
      WA --> WP["Panel y caché"]
    end
    PB <-->|"Bridge MQTT 3.1.1 · USB Gadget · micro/eqXX/#"| WB
    PA -->|"Solicita o renueva mandato por USB"| WA
    PA -. "HTTPS cuando lidera · salida ICS" .-> HF["Dataset y modelo · Hugging Face"]
    WA -. "HTTPS cuando lidera" .-> HF
    PA -. "HTTPS cuando lidera" .-> DR["Apps Script y carpeta Drive"]
    WA -. "HTTPS cuando lidera" .-> DR
    GH["GitHub Actions"] --> HF
    GH --> DR
```

El Uno y el Nano son autónomos. La Pi toma la conexión saliente del bridge hacia el listener del PC en la interfaz USB. El bridge usa MQTT 3.1.1 con sesión persistente para ser compatible con Mosquitto 2.0. Los clientes locales usan MQTT 5 para leer el resultado de PUBACK. El backend verifica la vigencia de mensajes al cruzar el bridge mediante sus marcas de tiempo. Serial, brokers, SQLite y panel operan dentro de esa red. La Pi usa la salida compartida de Windows para HTTPS si está disponible. Se usa el LED integrado y se omite el BH1750 por avería, según la adaptación descrita en la ficha.

El PC arbitra mandatos exclusivos de 15 s con renovación cada 5 s. Usa reloj monotónico para arbitrar y UTC para vigencia de muestras. La respuesta autenticada del PC también entrega su hora UTC. La Pi la usa para corregir la hora que aplica dentro del backend y descuenta la mitad del tiempo de ida y vuelta. Tras reiniciar, el PC espera 15 s para que expire cualquier mandato anterior. La Pi deja un margen de 1 s en su plazo. Una orden MQTT solo llega al USB si coincide con la reserva SQLite del PC, pertenece al mandato vigente y cumple su caducidad. Los informes e intentos usan identificadores estables.

Cada anfitrión guarda la lectura antes de publicarla. La cola de origen conserva la fila hasta recibir el PUBACK local y el acuse del otro backend, que se emite después de guardar en SQLite. Un reenvío conserva nodo, sesión y secuencia para deduplicar. Si un host está aislado, su panel mantiene las mediciones locales mientras la cola espera la réplica.

Con Pi caída, el PC asume al expirar el mandato de la Pi, conserva el histórico, PIR, radar y control manual del LED. El pronóstico queda suspendido por falta de distancia vigente. Con PC caído o USB aislado, la Pi conserva adquisición, panel y pronóstico con el modelo en caché. Pasados 15 s desde el último contacto con el PC, el panel de la Pi muestra «Líder PI (local)» y marca el Nano fuera de línea por antigüedad. El agente local registra las propuestas que sus reglas disparan y las marca rechazadas porque el LED requiere al PC. El arbitraje del LED, el latido compartido y las escrituras en nube requieren un mandato del PC. Este alcance evita dos autoridades sobre recursos compartidos cuando se corta Ethernet USB y los dos equipos siguen encendidos.

Al recuperar el contacto se abandona el liderazgo local. El PC cede el mandato a la Pi si `PREFER_PC=0` y el plazo de cuarentena terminó. Las operaciones HTTPS iniciadas antes del vencimiento pueden terminar durante la transición. Las exportaciones por host e informes usan destinos deterministas para reintentos. Si el PC apagado era el único cliente del enlace USB, abrir el panel directamente en la Pi o desde otro equipo que pueda alcanzarla.
