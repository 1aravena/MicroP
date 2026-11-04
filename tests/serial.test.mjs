import assert from "node:assert/strict";
import test from "node:test";
import { SerialConnection, describeConnectionError, findAuthorizedPort } from "../js/serial.js";
import { BOARDS } from "../js/boards.js";

test("mantiene conexiones independientes y rechaza reutilizar el mismo puerto", async (t) => {
  const bus = new EventTarget();
  let requested;
  bus.requestPort = async () => requested;
  const originalNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { serial: bus } });
  t.after(() => { if (originalNavigator) Object.defineProperty(globalThis, "navigator", originalNavigator); else delete globalThis.navigator; });
  const lines = { uno: [], nano: [] };
  const disconnected = [];
  function port() {
    const result = { opens: 0, closes: 0, commands: [] };
    result.open = async () => {
      result.opens += 1;
      result.readable = new ReadableStream({ start(controller) { result.input = controller; } });
      result.writable = new WritableStream({ write(data) {
        const command = new TextDecoder().decode(data).trim();
        result.commands.push(command);
        result.input.enqueue(new TextEncoder().encode(`@OK,${command.split(",")[0]}\n`));
      } });
    };
    result.close = async () => { result.closes += 1; };
    result.setSignals = async (signals) => { result.signals = signals; };
    return result;
  }
  const unoPort = port();
  const nanoPort = port();
  const connection = (id) => new SerialConnection({ onLine: (line) => lines[id].push(line), onDisconnect: () => disconnected.push(id), onError: (error) => { throw error; } });
  const uno = connection("uno");
  const nano = connection("nano");
  t.after(async () => { await uno.disconnect(); await nano.disconnect(); });
  requested = unoPort;
  await uno.connect();
  assert.deepEqual(unoPort.signals, { dataTerminalReady: true, requestToSend: true });
  await assert.rejects(nano.connect({ excludedPorts: [uno.port] }), /otra placa/);
  assert.equal(unoPort.opens, 1);
  assert.equal(unoPort.closes, 0);
  assert.equal(uno.connected, true);
  requested = nanoPort;
  await nano.connect({ excludedPorts: [uno.port] });
  await Promise.all([uno.sendCommand("CONFIG,4,5,6,7,8,1,0,0,1,1"), nano.sendCommand("START")]);
  assert.deepEqual(unoPort.commands, ["CONFIG,4,5,6,7,8,1,0,0,1,1"]);
  assert.deepEqual(nanoPort.commands, ["START"]);
  unoPort.input.enqueue(new TextEncoder().encode("1000,42.5,NA,"));
  unoPort.input.enqueue(new TextEncoder().encode("NA,180.5,0\r\n"));
  await new Promise(setImmediate);
  assert.equal(lines.uno.at(-1), "1000,42.5,NA,NA,180.5,0");
  assert.deepEqual(lines.nano, ["@OK,START"]);
  const event = new Event("disconnect");
  Object.defineProperty(event, "port", { value: nanoPort });
  bus.dispatchEvent(event);
  nanoPort.input.close();
  await new Promise(setImmediate);
  assert.deepEqual(disconnected, ["nano"]);
  assert.equal(uno.connected, true);
  assert.equal(nano.connected, false);
  await uno.disconnect();
  assert.equal(unoPort.closes, 1);
});

test("una respuesta asincrona READ no rechaza un comando en curso ni acepta prefijos incompletos", async () => {
  const lines = [];
  const serial = new SerialConnection({ onLine: (line) => lines.push(line), onDisconnect() {}, onError() {} });
  let acknowledged = false;
  serial.pendingCommand = { expected: "@OK,START", resolve() { acknowledged = true; }, reject() { assert.fail("READ no debe rechazar START"); }, timeout: null };
  serial.processLine("@ERR,READ,BH1750");
  serial.processLine("@OK,STARTING");
  assert.equal(acknowledged, false);
  serial.processLine("@OK,START");
  assert.equal(acknowledged, true);
  assert.equal(serial.pendingCommand, null);
  assert.equal(lines.length, 3);
});

test("un firmware que solo envia NANO_OK produce un diagnostico concreto al vencer STOP", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const serial = new SerialConnection({ onLine() {}, onDisconnect() {}, onError() {} });
  serial.connected = true;
  serial.writer = { async write() {} };
  serial.processLine("Arduino Uno preparado");
  serial.processLine("Esperando datos del Nano...");
  serial.processLine("NANO_OK");
  serial.processLine("NANO_OK");
  const pending = serial.sendCommand("STOP");
  const rejected = assert.rejects(pending, (error) => {
    assert.equal(error.code, "COMMAND_TIMEOUT");
    assert.equal(error.command, "STOP");
    assert.deepEqual(error.receivedLines, ["Arduino Uno preparado", "Esperando datos del Nano...", "NANO_OK"]);
    const description = describeConnectionError(new Error("fallo", { cause: error }), "Arduino UNO");
    assert.match(description, /se abrio/);
    assert.match(description, /NANO_OK/);
    assert.match(description, /arduino\/integrado\/integrado.ino/);
    return true;
  });
  await Promise.resolve();
  t.mock.timers.tick(4000);
  await rejected;
  assert.equal(serial.pendingCommand, null);
});

test("un puerto ocupado muestra como liberarlo sin confundirlo con falta de USB", () => {
  const description = describeConnectionError(new DOMException("Failed to open serial port.", "NetworkError"), "Arduino Nano 33 BLE");
  assert.match(description, /Arduino Nano 33 BLE/);
  assert.match(description, /ocupado/);
  assert.match(description, /Monitor Serial/);
});

test("reutiliza solo un puerto autorizado que coincida con la placa elegida", () => {
  const uno = { getInfo: () => ({ usbVendorId: 0x1a86, usbProductId: 0x7523 }) };
  const nano = { getInfo: () => ({ usbVendorId: 0x2341, usbProductId: 0x805a }) };
  const ports = [uno, nano];
  assert.equal(findAuthorizedPort(ports, BOARDS.uno.usbFilters), uno);
  assert.equal(findAuthorizedPort(ports, BOARDS.nano.usbFilters), nano);
  assert.equal(findAuthorizedPort(ports, BOARDS.uno.usbFilters, [uno]), null);
  assert.equal(findAuthorizedPort([], BOARDS.nano.usbFilters), null);
  assert.equal(findAuthorizedPort([uno, uno], BOARDS.uno.usbFilters), null);
  assert.equal(findAuthorizedPort([{ getInfo: () => ({ usbVendorId: 42, usbProductId: 42 }) }], BOARDS.uno.usbFilters), null);
});

test("espera el aviso de arranque del UNO antes de terminar la conexion", async (t) => {
  const originalNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  let input;
  const port = {
    async open() {
      this.readable = new ReadableStream({ start(controller) { input = controller; } });
      this.writable = new WritableStream();
    },
    async setSignals() {},
    async close() {},
  };
  const bus = new EventTarget();
  bus.requestPort = async () => port;
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { serial: bus } });
  const serial = new SerialConnection({ onLine() {}, onDisconnect() {}, onError() {} });
  t.after(async () => {
    await serial.disconnect();
    if (originalNavigator) Object.defineProperty(globalThis, "navigator", originalNavigator);
    else delete globalThis.navigator;
  });
  let resolved = false;
  const connecting = serial.connect().then(() => { resolved = true; });
  await new Promise(setImmediate);
  assert.equal(resolved, false);
  input.enqueue(new TextEncoder().encode("@READY\r\n"));
  await connecting;
  assert.equal(resolved, true);
  assert.equal(serial.ready, true);
});
