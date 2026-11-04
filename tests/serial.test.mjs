import assert from "node:assert/strict";
import test from "node:test";
import { BOARD_USB_FILTERS, SerialConnection, describeConnectionError, findAuthorizedPort } from "../js/serial.js";
import { FakePort, FakeSerial, tick } from "./helpers/fake-serial.mjs";

test("espera READY despues de 1,5 s y activa DTR/RTS antes de identificar el UNO", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const port = new FakePort("UNO");
  let signals;
  port.setSignals = async value => { signals = value; };
  const connection = new SerialConnection({ serialApi: new FakeSerial(port) });
  t.after(() => connection.disconnect());
  const connecting = connection.connect().then(async () => {
    assert.equal(await connection.sendCommand("INFO"), "@OK,INFO,2,UNO");
    assert.equal(await connection.sendCommand("STOP"), "@OK,STOP");
  });
  await new Promise(setImmediate);
  t.mock.timers.tick(2000);
  await new Promise(setImmediate);
  assert.deepEqual(port.commands, []);
  assert.deepEqual(signals, { dataTerminalReady: true, requestToSend: true });
  port.emit("\0\0@READY,2,UNO\r\n");
  await connecting;
  assert.deepEqual(port.commands, ["INFO", "STOP"]);
});

test("una placa ya encendida se identifica al vencer la espera sin otro READY", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const port = new FakePort("NANO");
  const connection = new SerialConnection({ serialApi: new FakeSerial(port) });
  t.after(() => connection.disconnect());
  const connecting = connection.connect();
  await new Promise(setImmediate);
  t.mock.timers.tick(3500);
  await connecting;
  assert.equal(await connection.sendCommand("INFO"), "@OK,INFO,2,NANO");
});

test("cerrar durante el arranque libera la espera y el puerto", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const port = new FakePort("UNO");
  const connection = new SerialConnection({ serialApi: new FakeSerial(port) });
  const connecting = assert.rejects(connection.connect(), /desconecto/);
  await new Promise(setImmediate);
  await connection.disconnect();
  await connecting;
  assert.equal(port.opened, false);
  assert.equal(connection.port, null);
});

test("selecciona un unico puerto autorizado y evita decidir entre placas ambiguas", () => {
  const port = (usbVendorId, usbProductId) => ({ getInfo: () => ({ usbVendorId, usbProductId }) });
  const uno = port(0x2341, 0x0043);
  const clone = port(0x1a86, 0x7523);
  const nano = port(0x2341, 0x805a);
  assert.equal(findAuthorizedPort([uno, nano], BOARD_USB_FILTERS.UNO), uno);
  assert.equal(findAuthorizedPort([clone], BOARD_USB_FILTERS.UNO), clone);
  assert.equal(findAuthorizedPort([uno, clone], BOARD_USB_FILTERS.UNO), null);
  assert.equal(findAuthorizedPort([nano], BOARD_USB_FILTERS.UNO), null);
});

test("reutiliza permisos existentes y excluye puertos ocupados por otra conexion", async t => {
  const uno = new FakePort("UNO");
  const nano = new FakePort("NANO");
  uno.getInfo = () => BOARD_USB_FILTERS.UNO[0];
  nano.getInfo = () => BOARD_USB_FILTERS.NANO[0];
  const api = new FakeSerial();
  api.getPorts = async () => [uno, nano];
  const a = new SerialConnection({ serialApi: api, usbFilters: BOARD_USB_FILTERS.UNO, resetMs: 0 });
  const b = new SerialConnection({ serialApi: api, usbFilters: BOARD_USB_FILTERS.NANO, resetMs: 0 });
  t.after(async () => { await a.disconnect(); await b.disconnect(); });
  await a.connect();
  assert.equal(findAuthorizedPort([uno], BOARD_USB_FILTERS.UNO), null);
  await b.connect();
  assert.equal(await a.sendCommand("INFO"), "@OK,INFO,2,UNO");
  assert.equal(await b.sendCommand("INFO"), "@OK,INFO,2,NANO");
  await a.disconnect();
  assert.equal(findAuthorizedPort([uno], BOARD_USB_FILTERS.UNO), uno);
  await a.connect();
  assert.equal(a.port, uno);
});

test("un timeout incluye el comando y el texto del firmware recibido", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const connection = new SerialConnection({ timeoutMs: 100 });
  connection.connected = true;
  connection.writer = { write() {} };
  connection.processLine("NANO_OK");
  connection.processLine("NANO_OK");
  const pending = assert.rejects(connection.sendCommand("INFO"), error => {
    assert.equal(error.code, "COMMAND_TIMEOUT");
    assert.equal(error.command, "INFO");
    assert.deepEqual(error.receivedLines, ["NANO_OK"]);
    assert.match(error.message, /NANO_OK/);
    assert.match(error.message, /protocolo 2/);
    return true;
  });
  t.mock.timers.tick(100);
  await pending;
});

test("un puerto ocupado indica como liberarlo y no queda reservado", async () => {
  const port = new FakePort("UNO");
  const open = port.open.bind(port);
  port.open = async () => { throw new DOMException("Failed to open serial port.", "NetworkError"); };
  const api = new FakeSerial(port, port);
  const connection = new SerialConnection({ serialApi: api, resetMs: 0 });
  await assert.rejects(connection.connect(), /Monitor Serial/);
  assert.equal(connection.port, null);
  assert.match(describeConnectionError(new DOMException("Failed to open serial port.", "NetworkError")), /ocupado/);
  port.open = open;
  await connection.connect();
  await connection.disconnect();
});

test("reconstruye lineas fragmentadas y descarta por completo una linea demasiado larga", async () => {
  const port = new FakePort("UNO"); const lines = []; const errors = [];
  const connection = new SerialConnection({ serialApi: new FakeSerial(port), resetMs: 0, onLine: line => lines.push(line), onError: error => errors.push(error) });
  await connection.connect();
  port.emit("UNO,1,10"); port.emit("00,20,NA,NA,100,0\r\n");
  port.emit("x".repeat(600)); port.emit("INVALID_SUFFIX\n@OK,STOP\n");
  await tick();
  assert.deepEqual(lines, ["UNO,1,1000,20,NA,NA,100,0", "@OK,STOP"]);
  assert.equal(errors.length, 1);
  await connection.disconnect();
});
test("un puerto no puede asignarse a las dos placas", async () => {
  const port = new FakePort("UNO"); const api = new FakeSerial(port, port);
  const a = new SerialConnection({ serialApi: api, resetMs: 0 });
  const b = new SerialConnection({ serialApi: api, resetMs: 0 });
  await a.connect(); await assert.rejects(b.connect(), /ya esta asignado/);
  assert.equal(a.connected, true); await a.disconnect();
});
test("ENABLE solo acepta la respuesta de su sensor y valor; errores de lectura no cancelan comandos", async () => {
  const port = new FakePort("UNO", { reply: false }); const api = new FakeSerial(port);
  const connection = new SerialConnection({ serialApi: api, resetMs: 0, timeoutMs: 100 });
  await connection.connect(); const reply = connection.sendCommand("ENABLE,SOUND,0");
  port.emit("@OK,ENABLE,PIR,0\n@OK,ENABLE,SOUND,1\n@ERR,READ,BH1750\n"); await tick();
  assert.ok(connection.pendingCommand);
  port.emit("@OK,ENABLE,SOUND,0\n"); assert.equal(await reply, "@OK,ENABLE,SOUND,0");
  await connection.disconnect();
});
test("un timeout de Uno y su desconexion no afectan comandos del Nano", async () => {
  const uno = new FakePort("UNO", { reply: false }); const nano = new FakePort("NANO");
  const api = new FakeSerial(uno, nano); let lost = 0;
  const a = new SerialConnection({ serialApi: api, resetMs: 0, timeoutMs: 15, onDisconnect: () => lost++ });
  const b = new SerialConnection({ serialApi: api, resetMs: 0 });
  await a.connect(); await b.connect();
  await assert.rejects(a.sendCommand("START"), /no respondio/);
  api.unplug(uno); await tick();
  assert.equal(lost, 1); assert.equal(b.connected, true);
  assert.equal(await b.sendCommand("INFO"), "@OK,INFO,2,NANO");
  await a.disconnect(); await b.disconnect();
});
test("errores de control y reinicios rechazan el comando pendiente", async () => {
  const port = new FakePort("UNO", { reply: false });
  const connection = new SerialConnection({ serialApi: new FakeSerial(port), resetMs: 0 });
  await connection.connect();
  const config = connection.sendCommand("CONFIG"); const failed = assert.rejects(config, /@ERR,CONFIG/);
  port.emit("@ERR,CONFIG,FORMAT\n"); await failed;
  const start = connection.sendCommand("START"); const reset = assert.rejects(start, /reinicio/);
  port.emit("@READY,2,UNO\n"); await reset;
  await connection.disconnect();
});

test("un fallo tardio de escritura no rechaza el siguiente comando", async () => {
  const connection = new SerialConnection({ timeoutMs: 15 });
  let rejectFirst;
  let writes = 0;
  connection.connected = true;
  connection.writer = { write() { return ++writes === 1 ? new Promise((_, reject) => { rejectFirst = reject; }) : Promise.resolve(); } };
  await assert.rejects(connection.sendCommand("START"), /no respondio/);
  const next = connection.sendCommand("STOP");
  rejectFirst(new Error("fallo anterior")); await tick();
  assert.equal(connection.pendingCommand.kind, "STOP");
  connection.processLine("@OK,STOP"); assert.equal(await next, "@OK,STOP");
});
