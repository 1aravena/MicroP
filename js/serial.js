const COMMAND_TIMEOUT_MS = 4000;
const ARDUINO_RESET_MS = 2500;

export function findAuthorizedPort(ports, usbFilters, excludedPorts = []) {
  const matches = ports.filter((port) => {
    if (excludedPorts.includes(port)) return false;
    const info = port.getInfo?.();
    return info && usbFilters.some((filter) => info.usbVendorId === filter.usbVendorId && info.usbProductId === filter.usbProductId);
  });
  // Si hay dos placas compatibles, el usuario debe distinguir sus puertos.
  return matches.length === 1 ? matches[0] : null;
}

export function describeConnectionError(error, boardName) {
  const cause = error.cause || error;
  if (cause.code === "COMMAND_TIMEOUT") {
    const received = cause.receivedLines?.filter((line) => !line.startsWith("@"));
    const detail = received?.length ? ` La placa envio: «${received.join(" / ").slice(0, 220)}».` : "";
    return `El puerto USB del ${boardName} se abrio, pero su programa no respondio a ${cause.command}.${detail} Carga arduino/integrado/integrado.ino en esta placa, cierra el Monitor Serial y vuelve a conectar.`;
  }
  if (cause.name === "NetworkError" || /failed to open serial port|access.*denied|acceso.*denegado/i.test(cause.message)) {
    return `No se pudo abrir el puerto del ${boardName}. Puede estar ocupado: cierra el Monitor Serial y el Serial Plotter de Arduino IDE y otras paginas que usen esta placa, y vuelve a conectar.`;
  }
  return `No fue posible conectar ${boardName}: ${cause.message || String(cause)}`;
}

export class SerialConnection {
  constructor({ onLine, onDisconnect, onError }) {
    this.onLine = onLine;
    this.onDisconnect = onDisconnect;
    this.onError = onError;
    this.port = null;
    this.reader = null;
    this.writer = null;
    this.connected = false;
    this.pendingCommand = null;
    this.receivedLines = [];
    this.ready = false;
    this.resolveReady = null;

    if ("serial" in navigator) {
      navigator.serial.addEventListener("disconnect", (event) => {
        if (event.port === this.port || event.target === this.port) this.handleUnexpectedDisconnect();
      });
    }
  }

  static isSupported() {
    return "serial" in navigator;
  }

  async connect({ excludedPorts = [], usbFilters = [] } = {}) {
    if (!SerialConnection.isSupported()) throw new Error("Web Serial no esta disponible en este navegador.");
    if (this.port) throw new Error("Esta conexion ya tiene un puerto abierto.");
    const authorized = usbFilters.length && navigator.serial.getPorts ? await navigator.serial.getPorts() : [];
    const selectedPort = findAuthorizedPort(authorized, usbFilters, excludedPorts) || await navigator.serial.requestPort();
    if (excludedPorts.includes(selectedPort)) throw new Error("Este puerto ya esta conectado a la otra placa. Selecciona un puerto diferente.");
    this.port = selectedPort;
    this.receivedLines = [];
    this.ready = false;
    try {
      await selectedPort.open({ baudRate: 115200 });
      this.reader = selectedPort.readable.getReader();
      this.writer = selectedPort.writable.getWriter();
      this.connected = true;
      this.readPromise = this.readLoop();
      if (selectedPort.setSignals) await selectedPort.setSignals({ dataTerminalReady: true, requestToSend: true });
      if (!this.ready) {
        let resetTimer;
        await new Promise((resolve) => {
          this.resolveReady = resolve;
          resetTimer = setTimeout(resolve, ARDUINO_RESET_MS);
        });
        clearTimeout(resetTimer);
        this.resolveReady = null;
      }
      if (!this.connected) throw new Error("Arduino se desconecto mientras se abria el puerto.");
    } catch (error) {
      this.connected = false;
      try {
        await this.reader?.cancel();
        await this.readPromise;
        this.writer?.releaseLock();
        if (selectedPort.readable || selectedPort.writable) await selectedPort.close();
      } catch {
        // Conserva el error original de apertura o desconexion.
      }
      this.reader = null;
      this.writer = null;
      this.port = null;
      throw error;
    }
  }

  async sendCommand(command) {
    if (!this.connected || !this.writer) throw new Error("Arduino no conectado.");
    if (this.pendingCommand) throw new Error("Hay otro comando Serial en curso.");

    const expected = `@OK,${command.split(",")[0]}`;
    let resolvePending;
    let rejectPending;
    const response = new Promise((resolve, reject) => {
      resolvePending = resolve;
      rejectPending = reject;
    });
    const timeout = setTimeout(() => {
      if (!this.pendingCommand) return;
      this.pendingCommand = null;
      const error = new Error(`Arduino no respondio a ${command.split(",")[0]}.`);
      error.code = "COMMAND_TIMEOUT";
      error.command = command.split(",")[0];
      error.receivedLines = [...this.receivedLines];
      rejectPending(error);
    }, COMMAND_TIMEOUT_MS);

    this.pendingCommand = { expected, resolve: resolvePending, reject: rejectPending, timeout };
    try {
      await this.writer.write(new TextEncoder().encode(`${command}\n`));
    } catch (error) {
      clearTimeout(timeout);
      this.pendingCommand = null;
      throw error;
    }
    return response;
  }

  async disconnect() {
    if (!this.port) return;
    this.connected = false;
    this.rejectPending("Conexion Serial cerrada.");
    try {
      await this.reader?.cancel();
      await this.readPromise;
    } catch {
      // El puerto puede desaparecer antes de completar el cierre.
    }
    try {
      this.writer?.releaseLock();
      await this.port.close();
    } finally {
      this.reader = null;
      this.writer = null;
      this.port = null;
    }
  }

  async readLoop() {
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (this.connected) {
        const { value, done } = await this.reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop();
        for (const rawLine of lines) {
          const line = rawLine.replace(/\r$/, "").trim();
          if (line) this.processLine(line);
        }
        if (buffer.length > 512) {
          buffer = "";
          this.onError(new Error("Linea Serial demasiado larga; fue descartada."));
        }
      }
    } catch (error) {
      if (this.connected) this.onError(error);
    } finally {
      try {
        this.reader?.releaseLock();
      } catch {
        // El bloqueo ya puede estar liberado tras una desconexion fisica.
      }
      this.reader = null;
      if (this.connected) this.handleUnexpectedDisconnect();
    }
  }

  processLine(line) {
    if (line === "@READY") {
      this.ready = true;
      this.resolveReady?.();
    }
    if (this.receivedLines.at(-1) !== line) {
      this.receivedLines.push(line);
      if (this.receivedLines.length > 8) this.receivedLines.shift();
    }
    if (line.startsWith("@ERR")) {
      const asynchronousReadError = line.startsWith("@ERR,READ,");
      if (this.pendingCommand && !asynchronousReadError) {
        const pending = this.pendingCommand;
        this.pendingCommand = null;
        clearTimeout(pending.timeout);
        pending.reject(new Error(line));
      }
      this.onLine(line);
      return;
    }

    if (this.pendingCommand && (line === this.pendingCommand.expected || line.startsWith(`${this.pendingCommand.expected},`))) {
      const pending = this.pendingCommand;
      this.pendingCommand = null;
      clearTimeout(pending.timeout);
      pending.resolve(line);
    }
    this.onLine(line);
  }

  rejectPending(message) {
    if (!this.pendingCommand) return;
    const pending = this.pendingCommand;
    this.pendingCommand = null;
    clearTimeout(pending.timeout);
    pending.reject(new Error(message));
  }

  handleUnexpectedDisconnect() {
    if (!this.connected) return;
    this.connected = false;
    this.rejectPending("Se perdio la conexion con Arduino.");
    try {
      this.writer?.releaseLock();
    } catch {
      // El sistema operativo puede haber retirado el puerto.
    }
    this.writer = null;
    this.port = null;
    this.onDisconnect();
  }
}
