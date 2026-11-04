import { ALLOWED_PINS, buildCsv, parseSampleLine, serializeConfig, validateConfig } from "./protocol.js";
import { SerialConnection, describeConnectionError } from "./serial.js";
import { SensorCharts } from "./charts.js";
import { BOARDS, SENSOR_KEYS, BoardSamples, boardIdsForMode, configForBoard } from "./boards.js";

const TARGET_RECORDS = 300;
const THEME_STORAGE_KEY = "microp-theme";
const BOARDS_STORAGE_KEY = "microp-boards";
const SENSOR_IDS = { "hc-enabled": "HC", "pir-enabled": "PIR", "radar-enabled": "RADAR", "lux-enabled": "LUX", "sound-enabled": "SOUND" };
const elements = {
  connectionStatus: document.querySelector("#connection-status"),
  phaseStatus: document.querySelector("#phase-status"),
  message: document.querySelector("#message"),
  mode: document.querySelector("#board-mode"),
  boardHelp: document.querySelector("#board-help"),
  assignments: [...document.querySelectorAll(".sensor-board-select")],
  apply: document.querySelector("#apply-btn"),
  start: document.querySelector("#start-btn"),
  stop: document.querySelector("#stop-btn"),
  download: document.querySelector("#download-btn"),
  count: document.querySelector("#records-count"),
  elapsed: document.querySelector("#elapsed-time"),
  target: document.querySelector("#target-message"),
  theme: document.querySelector("#theme-switch"),
  pinSelects: [...document.querySelectorAll(".pin-select")],
  toggles: [...document.querySelectorAll(".toggle input")],
  values: Object.fromEntries(Object.values(SENSOR_KEYS).map((key) => [key, document.querySelector(`#${key}-value`)])),
};
const state = {
  mode: "both",
  configured: false,
  capturing: false,
  busyCount: 0,
  phase: "disconnected",
  rows: [],
  appliedAssignments: {},
  captureStartedAt: 0,
  stoppedElapsedMs: 0,
  samples: null,
  mixedAssignments: { hc: "uno", pir: "nano", radar: "nano", lux: "uno", sound: "uno" },
  enabledPreferences: { hc: true, pir: true, radar: true, lux: true, sound: true },
};

try {
  elements.theme.checked = localStorage.getItem(THEME_STORAGE_KEY) === "mono";
  const saved = JSON.parse(localStorage.getItem(BOARDS_STORAGE_KEY));
  if (saved && ["uno", "nano", "both"].includes(saved.mode)) state.mode = saved.mode;
  for (const key of Object.values(SENSOR_KEYS)) {
    if (Object.hasOwn(BOARDS, saved?.assignments?.[key])) state.mixedAssignments[key] = saved.assignments[key];
  }
} catch { /* Las preferencias no son necesarias para usar la pagina. */ }
elements.mode.value = state.mode;
document.documentElement.dataset.theme = elements.theme.checked ? "mono" : "color";
const charts = new SensorCharts();
const boards = Object.fromEntries(Object.entries(BOARDS).map(([id, profile]) => [id, {
  ...profile,
  serial: new SerialConnection({
    onLine: (line) => handleSerialLine(id, line),
    onDisconnect: () => handleBoardDisconnect(id),
    onError: (error) => showMessage(`${profile.name}: ${friendlyError(error)}`, "error"),
  }),
  commandPromise: null,
  connectionError: "",
  appliedEnabled: {},
  panel: document.querySelector(`#${id}-connection`),
  status: document.querySelector(`#${id}-status`),
  button: document.querySelector(id === "uno" ? "#connect-btn" : "#nano-connect-btn"),
}]));

function selectedBoardIds() { return boardIdsForMode(state.mode); }
function allConnected() { return selectedBoardIds().every((id) => boards[id].serial.connected); }

elements.theme.addEventListener("change", () => {
  document.documentElement.dataset.theme = elements.theme.checked ? "mono" : "color";
  try { localStorage.setItem(THEME_STORAGE_KEY, elements.theme.checked ? "mono" : "color"); } catch { /* Preferencia opcional. */ }
  charts.redraw();
});
for (const select of elements.pinSelects) {
  for (const pin of ALLOWED_PINS) select.add(new Option(`D${pin}`, String(pin)));
  select.value = select.dataset.default;
}

function getConfig() {
  return {
    hcTrigger: Number(document.querySelector("#hc-trigger").value),
    hcEcho: Number(document.querySelector("#hc-echo").value),
    pirPin: Number(document.querySelector("#pir-pin").value),
    radarPin: Number(document.querySelector("#radar-pin").value),
    soundPin: Number(document.querySelector("#sound-pin").value),
    enabled: Object.fromEntries(elements.toggles.map((toggle) => [SENSOR_KEYS[SENSOR_IDS[toggle.id]], toggle.checked])),
    assignments: Object.fromEntries(elements.assignments.map((select) => [select.dataset.sensor, select.value])),
  };
}

function configurationErrors(config) {
  return selectedBoardIds().flatMap((id) => validateConfig(configForBoard(config, id)).map((error) => `${boards[id].shortName}: ${error}`));
}

function syncAssignments() {
  for (const select of elements.assignments) select.value = state.mixedAssignments[select.dataset.sensor];
  for (const toggle of elements.toggles) {
    const key = SENSOR_KEYS[SENSOR_IDS[toggle.id]];
    toggle.checked = selectedBoardIds().includes(state.mixedAssignments[key]) && state.enabledPreferences[key];
  }
}

function saveBoards() {
  try { localStorage.setItem(BOARDS_STORAGE_KEY, JSON.stringify({ mode: state.mode, assignments: state.mixedAssignments })); }
  catch { /* La seleccion sigue funcionando sin almacenamiento. */ }
}

function render() {
  const ids = selectedBoardIds();
  const connectedCount = ids.filter((id) => boards[id].serial.connected).length;
  const busy = state.busyCount > 0;
  elements.connectionStatus.textContent = ids.length === 1
    ? (connectedCount ? "Conectado" : "Desconectado") : `${connectedCount} de ${ids.length} placas conectadas`;
  elements.phaseStatus.textContent = { disconnected: "Desconectado", connected: "Conectado", partial: "Conexion parcial", configured: "Configurado", capturing: "Capturando", stopped: "Detenido" }[state.phase];
  elements.phaseStatus.dataset.phase = state.phase;
  elements.mode.disabled = state.capturing || busy;
  for (const [id, board] of Object.entries(boards)) {
    board.panel.hidden = !ids.includes(id);
    board.panel.dataset.connected = String(board.serial.connected);
    board.status.textContent = board.connectionError || `${board.serial.connected ? "Conectado por USB" : "Desconectado"} · ${board.voltage}`;
    board.panel.dataset.error = String(Boolean(board.connectionError));
    board.button.textContent = `${board.serial.connected ? "Desconectar" : "Conectar"} ${board.shortName}`;
    board.button.disabled = busy || state.capturing || !SerialConnection.isSupported();
    board.button.classList.toggle("secondary", board.serial.connected);
  }
  elements.boardHelp.textContent = state.mode === "both"
    ? "Conecta un puerto USB por placa y elige la placa de cada sensor antes de aplicar la configuracion."
    : `Se capturan solo los sensores asignados al ${BOARDS[state.mode].name}. Cierra el Monitor Serial antes de conectar.`;
  elements.apply.disabled = !allConnected() || state.capturing || busy;
  elements.start.disabled = !allConnected() || !state.configured || state.capturing || busy;
  elements.stop.disabled = !state.capturing || busy;
  elements.download.disabled = state.rows.length === 0;
  for (const select of elements.pinSelects) {
    const owner = select.closest(".sensor-card").querySelector(".sensor-board-select").value;
    select.disabled = state.capturing || busy || !ids.includes(owner);
  }
  for (const select of elements.assignments) select.disabled = state.mode !== "both" || state.capturing || busy;
  for (const toggle of elements.toggles) {
    const key = SENSOR_KEYS[SENSOR_IDS[toggle.id]];
    const included = ids.includes(state.mixedAssignments[key]);
    toggle.disabled = busy || !included;
    toggle.nextElementSibling.textContent = included ? (toggle.checked ? "Activo" : "Inactivo") : "Otra placa";
  }
  const luxBoard = document.querySelector("#lux-board").value;
  document.querySelector("#lux-board-hint").textContent = `Pines fijos por el bus I2C del ${BOARDS[luxBoard].name}.`;
  elements.count.textContent = `${state.rows.length} / ${TARGET_RECORDS}`;
  const remaining = Math.max(0, TARGET_RECORDS - state.rows.length);
  elements.target.textContent = remaining === 0 ? "✓ Minimo de 300 registros alcanzado" : `Faltan ${remaining} registros`;
  elements.target.classList.toggle("reached", remaining === 0);
  renderElapsed();
}

function showMessage(text, level = "info") {
  elements.message.textContent = text;
  elements.message.dataset.level = level;
}

function friendlyError(error) {
  const message = error?.message || String(error);
  return {
    "@ERR,CONFIG,FORMAT": "el comando de configuracion tiene un formato invalido.",
    "@ERR,CONFIG,PIN_RANGE": "la placa rechazo un pin fuera de D2-D12.",
    "@ERR,CONFIG,DUPLICATE_PIN": "hay un pin repetido entre funciones activas de la misma placa.",
    "@ERR,CONFIG,BH1750_NOT_FOUND": "no se detecto el BH1750 en el bus I2C de esta placa.",
    "@ERR,STATE,NOT_CONFIGURED": "primero debes aplicar una configuracion valida.",
    "@ERR,STATE,CAPTURE_ACTIVE": "deten la captura antes de cambiar la configuracion.",
    "@ERR,ENABLE,FORMAT": "el comando para activar el sensor es invalido.",
    "@ERR,COMMAND,TOO_LONG": "la placa descarto un comando demasiado largo.",
    "@ERR,READ,BH1750": "fallo una lectura del BH1750; la fila incompleta no fue registrada.",
    "@ERR,COMMAND,UNKNOWN": "la placa no reconoce el comando enviado. Carga el firmware integrado.",
  }[message] || message;
}

function updateConnectionPhase() {
  state.phase = allConnected() ? "connected" : selectedBoardIds().some((id) => boards[id].serial.connected) ? "partial" : "disconnected";
}

function markConfigurationPending() {
  if (state.capturing) return;
  state.configured = false;
  updateConnectionPhase();
  showMessage("Hay cambios pendientes. Conecta las placas seleccionadas y aplica la configuracion antes de iniciar.");
  render();
}

function setReadingsWaiting(enabled) {
  for (const [key, element] of Object.entries(elements.values)) element.textContent = enabled[key] ? "Esperando muestra" : "Desactivado";
}

function updateReadings(sample) {
  elements.values.hc.textContent = sample.distanceCm === null ? "Desactivado" : `${sample.distanceCm.toFixed(2)} cm`;
  elements.values.pir.textContent = sample.pir === null ? "Desactivado" : sample.pir ? "Detectado" : "No detectado";
  elements.values.radar.textContent = sample.radar === null ? "Desactivado" : sample.radar ? "Detectado" : "No detectado";
  elements.values.lux.textContent = sample.lux === null ? "Desactivado" : `${sample.lux.toFixed(2)} lux`;
  elements.values.sound.textContent = sample.sound === null ? "Desactivado" : sample.sound ? "Evento detectado" : "Sin evento";
}

function handleSerialLine(boardId, line) {
  const board = boards[boardId];
  if (line.startsWith("@")) {
    if (line.startsWith("@OK,ENABLE,")) {
      const [, , sensor, value] = line.split(",");
      if (SENSOR_KEYS[sensor] && (value === "0" || value === "1")) board.appliedEnabled[SENSOR_KEYS[sensor]] = value === "1";
    }
    if (line.startsWith("@ERR") && !state.busyCount) showMessage(`${board.name}: ${friendlyError(new Error(line))}`, "error");
    return;
  }
  if (!state.capturing || !selectedBoardIds().includes(boardId)) return;
  try {
    const sample = parseSampleLine(line, board.appliedEnabled);
    const combined = state.samples.add(boardId, sample, state.appliedAssignments);
    if (!combined) return;
    state.rows.push(combined);
    charts.setRows(state.rows);
    updateReadings(combined);
    render();
  } catch (error) { showMessage(`${board.name}: linea ignorada: ${error.message}`, "error"); }
}

async function runCommand(action) {
  state.busyCount += 1;
  render();
  try { return await action(); }
  finally { state.busyCount -= 1; render(); }
}

async function sendToBoard(id, command) {
  const board = boards[id];
  const pending = board.serial.sendCommand(command);
  board.commandPromise = pending;
  try { return await pending; }
  catch (error) { throw new Error(`${board.name}: ${friendlyError(error)}`, { cause: error }); }
  finally { if (board.commandPromise === pending) board.commandPromise = null; }
}

async function sendToSelectedBoards(commandForBoard) {
  const results = await Promise.allSettled(selectedBoardIds().map((id) => sendToBoard(id, commandForBoard(id))));
  const errors = results.filter((result) => result.status === "rejected").map((result) => result.reason.message);
  if (errors.length) throw new Error(errors.join(" "));
}

async function stopConnectedBoards() {
  const results = await Promise.allSettled(selectedBoardIds().map(async (id) => {
    const board = boards[id];
    try { await board.commandPromise; } catch { /* Detener incluso si fallo el comando anterior. */ }
    if (board.serial.connected) await sendToBoard(id, "STOP");
  }));
  return results.filter((result) => result.status === "rejected").map((result) => result.reason.message);
}

for (const [id, board] of Object.entries(boards)) board.button.addEventListener("click", async () => {
  if (state.busyCount || state.capturing) return;
  await runCommand(async () => {
    state.configured = false;
    board.connectionError = "";
    try {
      if (board.serial.connected) {
        await sendToBoard(id, "STOP");
        await board.serial.disconnect();
        showMessage(`${board.name} desconectado. Los registros siguen disponibles para descargar.`);
      } else {
        showMessage(`Selecciona el puerto USB del ${board.name}. Cierra su Monitor Serial antes de conectar.`);
        await board.serial.connect({ usbFilters: board.usbFilters, excludedPorts: Object.values(boards).filter((other) => other !== board).map((other) => other.serial.port).filter(Boolean) });
        // El Nano puede conservar una captura anterior al volver a abrir USB.
        await sendToBoard(id, "STOP");
        showMessage(`${board.name} conectado. Revisa la placa y los pines de cada sensor y aplica la configuracion.`, "success");
      }
    } catch (error) {
      if (board.serial.connected) await board.serial.disconnect();
      const cause = error.cause || error;
      if (error.name !== "NotFoundError") board.connectionError = cause.code === "COMMAND_TIMEOUT" ? "USB abierto, sin respuesta al protocolo" : "No se pudo abrir o verificar el puerto";
      showMessage(error.name === "NotFoundError" ? `Conexion de ${board.shortName} cancelada. Puedes volver a elegir su puerto.` : describeConnectionError(error, board.name), error.name === "NotFoundError" ? "info" : "error");
    }
    updateConnectionPhase();
  });
});

elements.mode.addEventListener("change", async () => {
  await runCommand(async () => {
    const nextMode = elements.mode.value;
    try {
      for (const [id, board] of Object.entries(boards)) {
        if (board.serial.connected) { await sendToBoard(id, "STOP"); await board.serial.disconnect(); }
      }
      state.mode = nextMode;
      state.configured = false;
      syncAssignments();
      saveBoards();
      updateConnectionPhase();
      setReadingsWaiting(getConfig().enabled);
      showMessage("Seleccion de placas actualizada. Conecta los puertos y revisa la asignacion de sensores. Los registros anteriores siguen disponibles.");
    } catch (error) {
      elements.mode.value = state.mode;
      state.configured = false;
      updateConnectionPhase();
      showMessage(`No se pudo cambiar de placa: ${friendlyError(error)}`, "error");
    }
  });
});

elements.apply.addEventListener("click", async () => {
  const config = getConfig();
  const errors = configurationErrors(config);
  if (errors.length) { showMessage(errors.join(" "), "error"); return; }
  await runCommand(async () => {
    state.configured = false;
    try {
      // Permite recuperarse de un STOP anterior que no se pudo confirmar.
      await sendToSelectedBoards(() => "STOP");
      await sendToSelectedBoards((id) => serializeConfig(configForBoard(config, id)));
      if (!allConnected()) throw new Error("Se perdio la conexion con una placa.");
      for (const id of selectedBoardIds()) boards[id].appliedEnabled = { ...configForBoard(config, id).enabled };
      state.appliedAssignments = { ...config.assignments };
      state.configured = true;
      state.phase = "configured";
      setReadingsWaiting(config.enabled);
      showMessage("Configuracion aceptada por las placas seleccionadas.", "success");
    } catch (error) { updateConnectionPhase(); showMessage(`No se pudo aplicar: ${friendlyError(error)}`, "error"); }
  });
});

elements.start.addEventListener("click", async () => {
  if (!state.configured || !allConnected()) return;
  await runCommand(async () => {
    try {
      await sendToSelectedBoards(() => "START");
      if (!allConnected()) throw new Error("Se perdio la conexion con una placa.");
      state.rows = [];
      state.samples = new BoardSamples(selectedBoardIds());
      charts.setRows(state.rows, { resetSelection: true });
      state.capturing = true;
      state.phase = "capturing";
      state.captureStartedAt = performance.now();
      state.stoppedElapsedMs = 0;
      setReadingsWaiting(getConfig().enabled);
      showMessage(state.mode === "both" ? "Captura iniciada. Cada registro reune muestras del mismo segundo de ambas placas." : "Captura iniciada: una muestra conjunta por segundo.", "success");
    } catch (error) {
      const stopErrors = await stopConnectedBoards();
      state.configured = false;
      updateConnectionPhase();
      showMessage(`No se pudo iniciar: ${friendlyError(error)} ${stopErrors.join(" ")}`.trim(), "error");
    }
  });
});

elements.stop.addEventListener("click", async () => {
  await runCommand(async () => {
    const errors = await stopConnectedBoards();
    stopCaptureState();
    if (errors.length) {
      state.configured = false;
      showMessage(`Registro detenido. No se pudo confirmar STOP en todas las placas: ${errors.join(" ")} Aplica la configuracion antes de volver a iniciar.`, "error");
    } else showMessage("Captura detenida. Puedes descargar el CSV o cambiar la configuracion.", "success");
  });
});

function stopCaptureState() {
  if (state.capturing) state.stoppedElapsedMs = performance.now() - state.captureStartedAt;
  state.capturing = false;
  state.samples = null;
  updateConnectionPhase();
  if (allConnected()) state.phase = "stopped";
}

async function handleBoardDisconnect(id) {
  const wasCapturing = state.capturing;
  stopCaptureState();
  state.configured = false;
  showMessage(`${boards[id].name} desconectado. El registro se detuvo; las muestras recibidas siguen disponibles para descargar.`, "error");
  render();
  if (wasCapturing) await runCommand(async () => {
    const errors = await stopConnectedBoards();
    if (errors.length) showMessage(`${boards[id].name} desconectado. Registro detenido. ${errors.join(" ")}`, "error");
  });
}

for (const select of elements.pinSelects) select.addEventListener("change", markConfigurationPending);
for (const select of elements.assignments) select.addEventListener("change", () => {
  state.mixedAssignments[select.dataset.sensor] = select.value;
  saveBoards();
  markConfigurationPending();
});

for (const toggle of elements.toggles) toggle.addEventListener("change", async () => {
  const key = SENSOR_KEYS[SENSOR_IDS[toggle.id]];
  if (!state.capturing) { state.enabledPreferences[key] = toggle.checked; markConfigurationPending(); return; }
  const requestedValue = toggle.checked;
  const sensor = SENSOR_IDS[toggle.id];
  const errors = configurationErrors(getConfig());
  if (errors.length) { toggle.checked = !requestedValue; showMessage(errors.join(" "), "error"); return; }
  const id = state.appliedAssignments[SENSOR_KEYS[sensor]];
  await runCommand(async () => {
    try {
      await sendToBoard(id, `ENABLE,${sensor},${requestedValue ? 1 : 0}`);
      boards[id].appliedEnabled[SENSOR_KEYS[sensor]] = requestedValue;
      state.enabledPreferences[key] = requestedValue;
      elements.values[SENSOR_KEYS[sensor]].textContent = requestedValue ? "Esperando muestra" : "Desactivado";
      if (state.capturing) showMessage(`${sensor} ${requestedValue ? "activado" : "desactivado"} en ${boards[id].shortName}.`, "success");
    } catch (error) { toggle.checked = !requestedValue; showMessage(`No se pudo cambiar ${sensor}: ${friendlyError(error)}`, "error"); }
  });
});

elements.download.addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([buildCsv(state.rows)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `muestras-arduino-${new Date().toISOString().replace(/[:.]/g, "-")}.csv`;
  link.click();
  URL.revokeObjectURL(url);
});

function renderElapsed() {
  const totalSeconds = Math.floor((state.capturing ? performance.now() - state.captureStartedAt : state.stoppedElapsedMs) / 1000);
  elements.elapsed.textContent = `${String(Math.floor(totalSeconds / 60)).padStart(2, "0")}:${String(totalSeconds % 60).padStart(2, "0")}`;
}
setInterval(renderElapsed, 250);
syncAssignments();
if (!SerialConnection.isSupported()) showMessage("Web Serial no esta disponible. Usa Google Chrome de escritorio o un navegador Chromium compatible.", "error");
render();
