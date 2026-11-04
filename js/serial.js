const claimedPorts = new Set();

export const BOARD_USB_FILTERS = {
  UNO: [
    { usbVendorId: 0x2341, usbProductId: 0x0043 },
    { usbVendorId: 0x2341, usbProductId: 0x0001 },
    { usbVendorId: 0x2a03, usbProductId: 0x0043 },
    { usbVendorId: 0x1a86, usbProductId: 0x7523 },
  ],
  NANO: [{ usbVendorId: 0x2341, usbProductId: 0x805a }],
};

export function findAuthorizedPort(ports, usbFilters) {
  const matches = ports.filter(port => {
    if (claimedPorts.has(port)) return false;
    const info = port.getInfo?.();
    return info && usbFilters.some(filter => info.usbVendorId === filter.usbVendorId && info.usbProductId === filter.usbProductId);
  });
  return matches.length === 1 ? matches[0] : null;
}

export function describeConnectionError(error) {
  if (error.code === "COMMAND_TIMEOUT") {
    const received = error.receivedLines.filter(line => !line.startsWith("@"));
    const detail = received.length ? ` La placa envio: «${received.join(" / ").slice(0, 220)}».` : "";
    return `El puerto USB se abrio, pero el programa no respondio a ${error.command}.${detail} Comprueba que tenga el firmware de protocolo 2 para su placa y cierra el Monitor Serial antes de reconectar.`;
  }
  if (error.name === "NetworkError" || /failed to open serial port|access.*denied|acceso.*denegado/i.test(error.message)) {
    return "No se pudo abrir el puerto USB. Puede estar ocupado: cierra el Monitor Serial, el Serial Plotter y otras paginas que usen esta placa, y vuelve a conectar.";
  }
  return error.message;
}

export class SerialConnection {
  constructor({ onLine = () => {}, onDisconnect = () => {}, onError = () => {},
    serialApi = globalThis.navigator?.serial, usbFilters = [], resetMs = 3500, timeoutMs = 4000 } = {}) {
    Object.assign(this, { onLine, onDisconnect, onError, serialApi, usbFilters, resetMs, timeoutMs });
    this.port = null;
    this.connected = false;
    this.pendingCommand = null;
    this.closing = null;
    this.ready = false;
    this.resolveReady = null;
    this.receivedLines = [];
    serialApi?.addEventListener("disconnect", event => {
      if (this.port && (event.port === this.port || event.target === this.port)) this.handleUnexpectedDisconnect();
    });
  }

  static isSupported() { return Boolean(globalThis.navigator?.serial); }

  async connect() {
    if (!this.serialApi) throw new Error("Web Serial no disponible. Usa Chrome de escritorio y localhost o HTTPS.");
    if (this.port || this.closing) throw new Error("La conexion ya esta abierta o cerrandose.");
    const authorized = this.usbFilters.length && this.serialApi.getPorts ? await this.serialApi.getPorts() : [];
    const port = findAuthorizedPort(authorized, this.usbFilters) || await this.serialApi.requestPort();
    if (claimedPorts.has(port)) throw new Error("Este puerto ya esta asignado a otra placa.");
    claimedPorts.add(port);
    this.port = port;
    this.ready = false;
    this.receivedLines = [];
    try {
      await port.open({ baudRate: 115200 });
      this.reader = port.readable.getReader();
      this.writer = port.writable.getWriter();
      this.connected = true;
      this.readPromise = this.readLoop(this.reader);
      await port.setSignals?.({ dataTerminalReady: true, requestToSend: true });
      if (!this.ready) {
        let resetTimer;
        try {
          await new Promise(resolve => {
            this.resolveReady = resolve;
            resetTimer = setTimeout(resolve, this.resetMs);
          });
        } finally {
          clearTimeout(resetTimer);
          this.resolveReady = null;
        }
      }
      if (!this.connected) throw new Error("La placa se desconecto durante la apertura.");
    } catch (error) {
      await this.disconnect();
      throw new Error(describeConnectionError(error), { cause: error });
    }
  }

  sendCommand(command) {
    if (!this.connected || !this.writer) return Promise.reject(new Error("Placa no conectada."));
    if (this.pendingCommand) return Promise.reject(new Error("Hay otro comando en curso en esta placa."));
    const tokens = command.split(",");
    return new Promise((resolve, reject) => {
      const pending = { kind: tokens[0], tokens, resolve, reject };
      const fail = message => { if (this.pendingCommand === pending) this.rejectPending(message); };
      pending.timeout = setTimeout(() => {
        const error = new Error();
        Object.assign(error, { code: "COMMAND_TIMEOUT", command: pending.kind, receivedLines: [...this.receivedLines] });
        error.message = describeConnectionError(error);
        fail(error);
      }, this.timeoutMs);
      this.pendingCommand = pending;
      try {
        Promise.resolve(this.writer.write(new TextEncoder().encode(`${command}\n`)))
          .catch(error => fail(error.message));
      } catch (error) { fail(error.message); }
    });
  }

  processLine(line) {
    line = line.replace(/^\0+/, "");
    if (this.receivedLines.at(-1) !== line) {
      this.receivedLines.push(line);
      if (this.receivedLines.length > 8) this.receivedLines.shift();
    }
    const tokens = line.split(",");
    const pending = this.pendingCommand;
    if (tokens[0] === "@READY") {
      this.ready = true;
      this.resolveReady?.();
      this.rejectPending("La placa se reinicio; vuelve a configurar.");
    }
    if (pending && tokens[0] === "@ERR" && tokens[1] !== "READ") this.rejectPending(line);
    else if (pending && tokens[0] === "@OK" && tokens[1] === pending.kind) {
      const matches = pending.kind === "ENABLE"
        ? tokens.length === 4 && tokens[2] === pending.tokens[1] && tokens[3] === pending.tokens[2]
        : pending.kind === "INFO" ? tokens.length === 4 : tokens.length === 2;
      if (matches && this.pendingCommand === pending) {
        clearTimeout(pending.timeout);
        this.pendingCommand = null;
        pending.resolve(line);
      }
    }
    this.onLine(line);
  }

  async readLoop(reader) {
    const decoder = new TextDecoder();
    let buffer = "";
    let discarding = false;
    try {
      while (this.connected) {
        const { value, done } = await reader.read();
        if (done) break;
        for (const char of decoder.decode(value, { stream: true })) {
          if (char === "\n") {
            if (!discarding && buffer.trim()) this.processLine(buffer.replace(/\r$/, ""));
            buffer = "";
            discarding = false;
          } else if (!discarding) {
            buffer += char;
            if (buffer.length > 512) {
              buffer = "";
              discarding = true;
              this.onError(new Error("Linea Serial demasiado larga; descartada hasta el siguiente salto de linea."));
            }
          }
        }
      }
    } catch (error) { if (this.connected) this.onError(error); }
    finally {
      reader.releaseLock();
      if (this.reader === reader) this.reader = null;
      if (this.connected) queueMicrotask(() => this.handleUnexpectedDisconnect());
    }
  }

  rejectPending(message) {
    const pending = this.pendingCommand;
    if (!pending) return;
    this.pendingCommand = null;
    clearTimeout(pending.timeout);
    pending.reject(message instanceof Error ? message : new Error(message));
  }

  handleUnexpectedDisconnect() { void this.close(true); }
  disconnect() { return this.close(false); }

  close(unexpected) {
    if (this.closing) return this.closing;
    const port = this.port;
    const wasConnected = this.connected;
    this.connected = false;
    this.resolveReady?.();
    this.rejectPending("Conexion Serial cerrada.");
    if (unexpected && wasConnected) this.onDisconnect();
    this.closing = (async () => {
      try { await this.reader?.cancel(); } catch { /* USB retirado. */ }
      await this.readPromise;
      try { this.writer?.releaseLock(); } catch { /* Limpieza tras desconexion. */ }
      try { if (port?.readable || port?.writable) await port.close(); } catch { /* Puerto retirado. */ }
      claimedPorts.delete(port);
      this.port = null;
      this.writer = null;
      this.reader = null;
      this.readPromise = null;
    })().finally(() => { this.closing = null; });
    return this.closing;
  }
}
