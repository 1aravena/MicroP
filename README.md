# Deteccion y seguridad de acceso — Grupo 2

Proyecto experimental de la Solemne 1. Un Arduino UNO y un Arduino Nano 33 BLE adquieren cinco sensores repartidos entre ambas placas. La pagina web estatica permite elegir **Arduino UNO**, **Arduino Nano 33 BLE** o **Ambas placas**, conectar sus puertos USB por separado, configurar pines, activar sensores, ver lecturas y graficos temporales y descargar la sesion como un solo CSV sin backend ni almacenamiento remoto. La comunicacion con el Nano tambien es por USB.

La seleccion inicial es **Ambas placas**, con esta distribucion editable desde **Placa del sensor** en cada tarjeta:

| Arduino UNO | Arduino Nano 33 BLE |
| --- | --- |
| HC-SR04 (distancia) | HC-SR501 (movimiento infrarrojo) |
| BH1750 / GY-30 (iluminancia) | RCWL-0516 (movimiento por microondas) |
| LM393 sonido digital | |

Al elegir una sola placa, se capturan unicamente sus sensores asignados; los de la otra placa quedan desactivados. Para cambiar la distribucion, selecciona **Ambas placas**. La pagina recuerda la seleccion y la distribucion al recargar. Cambiar de modo cierra las conexiones y exige volver a conectar y aplicar la configuracion; los registros anteriores siguen disponibles para descarga.

## Sensores

| Sensor | Variable | Conexion de datos |
| --- | --- | --- |
| HC-SR04 | Distancia en cm | Trigger y Echo configurables |
| HC-SR501 | Movimiento 0/1 | Pin digital configurable |
| RCWL-0516 | Movimiento 0/1 | Pin digital configurable |
| BH1750 / GY-30 | Iluminancia en lux | SDA=A4 y SCL=A5, fijos por I2C |
| LM393 sonido | Evento acustico 0/1 | Pin digital configurable |

Los pines configurables pueden ser D2 a D12. D0 y D1 quedan reservados para Serial y D13 no se utiliza. La interfaz impide que dos funciones **activas de la misma placa** compartan un pin. Dos placas distintas pueden usar el mismo numero de pin. SDA=A4 y SCL=A5 son fijos en ambas placas.

## Dependencias Arduino

En Arduino IDE, abre **Herramientas > Administrar bibliotecas** e instala:

- `BH1750` de Christopher Laws (claws).
- `NewPing` de Tim Eckel.

`BH1750` se utiliza en el programa integrado y en su prueba individual. `NewPing` se utiliza en `arduino/individuales/hc_sr04.ino`. El firmware integrado lee el HC-SR04 directamente con `pulseIn()` y un tiempo maximo: NewPing fija Trigger/Echo al construir el objeto y no ofrece setters para cambiarlos durante la ejecucion. Evitar reconstrucciones dinamicas mantiene el codigo y la memoria del Uno simples y predecibles.

## Conexion sugerida

Cada modulo debe compartir GND con la placa a la que esta conectado.

| Modulo | Placa | Alimentacion | Señal predeterminada |
| --- | --- | --- | --- |
| HC-SR04 | UNO | VCC a 5V, GND a GND | Trigger D4, Echo D5 |
| HC-SR501 | Nano 33 BLE | VCC segun el modulo, GND a GND | OUT D6 |
| RCWL-0516 | Nano 33 BLE | VIN segun el modulo, GND a GND | OUT D7 |
| BH1750 / GY-30 | UNO | VCC y GND segun el modulo | SDA A4, SCL A5 |
| LM393 sonido | UNO | VCC a 5V, GND a GND | DO D8 |

El Nano 33 BLE trabaja con señales de **3,3 V** y sus entradas no toleran 5 V. Revisa el nivel de salida de cualquier modulo que le asignes; adapta el nivel si corresponde. Consulta la [documentacion oficial del Nano 33 BLE](https://docs.arduino.cc/hardware/nano-33-ble/).

Si cambias un pin en la pagina, mueve tambien el cable correspondiente. Los potenciometros o ajustes fisicos de PIR y LM393 no se controlan por software.

## Cargar el firmware integrado

1. Abre `arduino/integrado/integrado.ino` en Arduino IDE.
2. Selecciona la placa de destino (**Arduino Uno** o **Arduino Nano 33 BLE**) y su puerto correcto. Para el Nano, instala el paquete **Arduino Mbed OS Nano Boards** desde el Gestor de placas si falta.
3. Instala la biblioteca BH1750 si falta.
4. Compila y carga el mismo sketch en **cada placa que vayas a usar**, seleccionando su modelo y puerto antes de cada carga. Los sketches individuales solo sirven para el Monitor Serial; la pagina requiere el firmware integrado para recibir `CONFIG`, `START`, `STOP` y `ENABLE`.
5. Cierra el Monitor Serial antes de conectar desde la pagina; un puerto no puede ser usado por ambas aplicaciones al mismo tiempo.

El firmware usa 115200 baudios. Al iniciar una captura espera 1000 ms antes de la primera fila y luego programa las lecturas con `millis()`. No se detiene automaticamente al alcanzar 300 registros.

### Si la pagina no conecta

- **No se pudo abrir el puerto:** cierra el Monitor Serial y el Serial Plotter del Arduino IDE y desconecta otras paginas que usen la placa. Un puerto solo puede estar abierto por una aplicacion a la vez. No es necesario cerrar todo el IDE.
- **USB abierto, sin respuesta al protocolo:** la placa se pudo abrir, pero no contesto el comando `STOP`. Revisa que tenga cargado `arduino/integrado/integrado.ino`, no un programa que solo imprima `NANO_OK` o reenvie texto entre placas. Ver texto en el Monitor Serial demuestra la conexion USB, pero la pagina tambien necesita respuestas `@OK` a sus comandos.
- La pagina muestra las ultimas lineas recibidas cuando falta la respuesta del firmware, activa DTR/RTS al abrir USB y espera `@READY` del firmware (hasta 2,5 segundos) antes de enviar el primer comando. Esto permite que el UNO termine de reiniciarse al abrir el puerto.
- Al reconectar, reutiliza el puerto previamente autorizado si hay un unico dispositivo que coincide con el modelo seleccionado (incluye el UNO con CH340). Si hay varios candidatos o la placa no tiene permiso previo, abre el selector de puertos; no concede permisos nuevos automaticamente.

La conexion de la pagina usa un cable USB por placa; no depende de que el UNO y el Nano se reenvien datos por TX/RX.

## Abrir la pagina localmente

Web Serial requiere un contexto seguro. Usa Chrome de escritorio y sirve esta carpeta desde `localhost`, por ejemplo:

```bash
python3 -m http.server 8000
```

Abre `http://localhost:8000`. No abras `index.html` directamente porque los modulos JavaScript pueden ser bloqueados por el navegador.

## Uso durante la demostracion

1. Elige **Placas de la captura**. En **Ambas placas**, pulsa **Conectar UNO** y **Conectar Nano 33 BLE** por separado, seleccionando el puerto USB correspondiente en cada caso. No se puede reutilizar el mismo puerto para ambas conexiones.
2. Revisa **Placa del sensor** en cada tarjeta y activa solamente los sensores que quieras probar. La distribucion inicial corresponde a la tabla anterior.
3. Selecciona los pines que coincidan con el cableado de cada placa. A4/A5 del BH1750 no cambian.
4. Pulsa **Aplicar configuracion**. Se envia a cada placa solo la activacion de sus sensores asignados. Cada placa vuelve a validar rango, duplicados y presencia del BH1750 cuando esta activo.
5. Pulsa **Iniciar captura**. Los selectores de pines quedan bloqueados.
6. Observa las lecturas. Los interruptores siguen disponibles; un cambio valido se envia con `ENABLE`.
7. Para cambiar pines o reasignar sensores, pulsa **Detener captura**, modifica, aplica y vuelve a iniciar. El comando `ENABLE` se envia solo a la placa del sensor.
8. Mantiene la sesion oficial aproximadamente cinco minutos hasta ver `✓ Minimo de 300 registros alcanzado`.
9. Deten la captura y pulsa **Descargar CSV**.

Cada nueva captura limpia las filas de la captura anterior. Antes de iniciar una nueva, descarga cualquier sesion que necesites conservar. Una desconexion fisica de cualquiera de las placas detiene el registro e intenta detener tambien la otra placa; las filas ya recibidas siguen disponibles para descarga mientras no se recargue la pagina. Puedes cerrar un puerto con su boton **Desconectar** mientras la captura esta detenida.

Con ambas placas, la pagina une las muestras del mismo segundo relativo al `START` de cada una y conserva el mayor `tiempo_ms` de la pareja. Solo cuenta un registro cuando recibe muestras validas de ambas; no rellena huecos con lecturas antiguas. Los relojes de las placas son independientes: esta agrupacion por segundo no es una sincronizacion fisica de las mediciones. Si falla el inicio en una placa, se intenta detener ambas y se conservan las filas de la captura anterior.

Cada tarjeta grafica toda la captura del sensor. Señala un punto o enfoca el grafico y usa las flechas izquierda/derecha para consultar tiempo y valor exactos; las flechas Inicio/Fin llevan a la primera o ultima muestra. Los graficos dejan espacios cuando un sensor esta desactivado. Distancia e iluminancia muestran minimo y maximo; los sensores digitales cuentan episodios al pasar de 0 a 1. El interruptor **Blanco y negro** cambia a fondo negro y trazos blancos y recuerda la preferencia al recargar.

## Archivo CSV

La cabecera es siempre:

```text
tiempo_ms,distancia_cm,pir_estado,radar_estado,lux,sonido_estado
```

| Columna | Significado |
| --- | --- |
| `tiempo_ms` | Milisegundos desde que Arduino inicio la captura |
| `distancia_cm` | Distancia HC-SR04 en centimetros; 0.00 indica que no hubo eco dentro del limite |
| `pir_estado` | HC-SR501: 0 sin movimiento, 1 con movimiento |
| `radar_estado` | RCWL-0516: 0 sin movimiento, 1 con movimiento |
| `lux` | Iluminancia BH1750 en lux |
| `sonido_estado` | LM393: 0 sin evento, 1 evento detectado |

Un sensor desactivado ocupa `NA`; el orden y la cantidad de columnas nunca cambian. La pagina solo guarda filas validas recibidas realmente desde Arduino y descarta una linea malformada sin detener la sesion.

## Protocolo Serial

La pagina envia una instruccion por linea a cada puerto. Los sensores de la otra placa se configuran como desactivados y sus columnas se reciben como `NA`. Con la distribucion predeterminada, se envia `CONFIG,4,5,6,7,8,1,0,0,1,1` al UNO y `CONFIG,4,5,6,7,8,0,1,1,0,0` al Nano.

```text
CONFIG,trigger,echo,pir,radar,sonido,hc_on,pir_on,radar_on,lux_on,sonido_on
START
STOP
ENABLE,PIR,1
```

Las respuestas de control comienzan con `@OK` o `@ERR`. Las muestras no llevan prefijo y siempre contienen las seis columnas del CSV, por ejemplo:

```text
1000,84.30,0,0,182.50,0
2000,NA,1,NA,NA,0
```

## Pruebas individuales

Los cinco programas requeridos estan en subcarpetas de `arduino/individuales/`. Arduino exige que el archivo principal tenga el mismo nombre que su carpeta y compila juntos todos los `.ino` ubicados en un mismo directorio; por eso cada prueba tiene su propia carpeta:

- `hc_sr04/hc_sr04.ino`
- `hc_sr501/hc_sr501.ino`
- `rcwl0516/rcwl0516.ino`
- `bh1750/bh1750.ino`
- `lm393_sonido/lm393_sonido.ino`

Cada programa lee solamente su sensor y muestra un resultado comprensible en el Monitor Serial a 115200 baudios. Carga un sketch a la vez y conecta el modulo al pin indicado en sus comentarios. Para usar luego la pagina, vuelve a cargar el firmware integrado en esa placa.

## Verificacion del codigo web

Con Node.js, ejecuta `node --test tests/*.test.mjs`. Las pruebas cubren el protocolo, los graficos, la separacion de configuraciones por placa, los conflictos de pines y la agrupacion de muestras sin reutilizar datos de otro segundo.

## Publicar en GitHub Pages

1. Sube esta carpeta a un repositorio de GitHub.
2. En el repositorio abre **Settings > Pages**.
3. En **Build and deployment**, selecciona **Deploy from a branch**.
4. Elige la rama principal y la carpeta `/ (root)`.
5. Abre la URL HTTPS publicada con Chrome de escritorio.

GitHub Pages solo sirve los archivos estaticos; los datos viajan entre el navegador y el Arduino local y no se suben a GitHub.

## Secuencia recomendada de evaluacion

- Prueba HC-SR04 con al menos dos distancias.
- Prueba presencia y ausencia con HC-SR501.
- Prueba RCWL-0516 y compara su respuesta con el PIR.
- Prueba al menos dos niveles de iluminacion con BH1750.
- Ajusta fisicamente el LM393 y genera un cambio controlado 0/1.
- Activa los cinco sensores y registra 300 o mas filas durante la adquisicion integrada.
