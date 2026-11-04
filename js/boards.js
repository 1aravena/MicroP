import { parseSampleLine } from "./protocol.js";

export const BOARDS = {
  uno: {
    name: "Arduino UNO", shortName: "UNO", voltage: "5 V",
    usbFilters: [
      { usbVendorId: 0x2341, usbProductId: 0x0043 },
      { usbVendorId: 0x2341, usbProductId: 0x0001 },
      { usbVendorId: 0x2a03, usbProductId: 0x0043 },
      { usbVendorId: 0x1a86, usbProductId: 0x7523 },
    ],
  },
  nano: {
    name: "Arduino Nano 33 BLE", shortName: "Nano 33 BLE", voltage: "3,3 V",
    usbFilters: [{ usbVendorId: 0x2341, usbProductId: 0x805a }],
  },
};
export const SENSOR_KEYS = { HC: "hc", PIR: "pir", RADAR: "radar", LUX: "lux", SOUND: "sound" };
const SAMPLE_FIELDS = { hc: "distanceCm", pir: "pir", radar: "radar", lux: "lux", sound: "sound" };

export function boardIdsForMode(mode) {
  if (mode === "both") return Object.keys(BOARDS);
  if (Object.hasOwn(BOARDS, mode)) return [mode];
  throw new Error("Selecciona una placa valida.");
}

export function configForBoard(config, boardId) {
  return {
    ...config,
    enabled: Object.fromEntries(Object.entries(config.enabled).map(([sensor, enabled]) => [
      sensor, enabled && config.assignments[sensor] === boardId,
    ])),
  };
}

// Agrupa el mismo segundo relativo al START de cada placa. No reutiliza lecturas
// anteriores ni completa una fila cuando falta la muestra de alguna placa.
export class BoardSamples {
  constructor(boardIds) {
    this.boardIds = [...boardIds];
    this.pending = new Map();
    this.lastEmittedSecond = -1;
    this.latestSecond = -1;
  }

  add(boardId, sample, assignments) {
    if (!this.boardIds.includes(boardId)) throw new Error("Muestra de una placa fuera de la captura.");
    if (this.boardIds.length === 1) return sample;
    const second = Math.round(sample.timeMs / 1000);
    this.latestSecond = Math.max(this.latestSecond, second);
    if (second <= this.lastEmittedSecond || second < this.latestSecond - 2) return null;
    const group = this.pending.get(second) || new Map();
    group.set(boardId, sample);
    this.pending.set(second, group);
    // Mantiene un limite aun si una placa deja de entregar muestras validas.
    for (const key of this.pending.keys()) {
      if (key < this.latestSecond - 2) this.pending.delete(key);
    }
    if (!this.boardIds.every((id) => group.has(id))) return null;

    const tokens = [String(Math.max(...this.boardIds.map((id) => group.get(id).timeMs)))];
    const enabled = {};
    for (const [sensor, field] of Object.entries(SAMPLE_FIELDS)) {
      const value = group.get(assignments[sensor])?.[field] ?? null;
      enabled[sensor] = value !== null;
      tokens.push(value === null ? "NA" : String(value));
    }
    this.lastEmittedSecond = second;
    for (const key of this.pending.keys()) {
      if (key <= second) this.pending.delete(key);
    }
    return parseSampleLine(tokens.join(","), enabled);
  }
}
