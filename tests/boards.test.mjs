import assert from "node:assert/strict";
import test from "node:test";
import { BoardSamples, boardIdsForMode, configForBoard } from "../js/boards.js";
import { buildCsv, parseSampleLine, serializeConfig, validateConfig } from "../js/protocol.js";

const config = {
  hcTrigger: 4, hcEcho: 5, pirPin: 6, radarPin: 7, soundPin: 8,
  enabled: { hc: true, pir: true, radar: true, lux: true, sound: true },
  assignments: { hc: "uno", pir: "nano", radar: "nano", lux: "uno", sound: "uno" },
};
const uno = (time = 1000) => parseSampleLine(`${time},42.50,NA,NA,180.50,0`, configForBoard(config, "uno").enabled);
const nano = (time = 1000) => parseSampleLine(`${time},NA,1,0,NA,NA`, configForBoard(config, "nano").enabled);

test("selecciona UNO, Nano o ambas placas y rechaza modos desconocidos", () => {
  assert.deepEqual(boardIdsForMode("uno"), ["uno"]);
  assert.deepEqual(boardIdsForMode("nano"), ["nano"]);
  assert.deepEqual(boardIdsForMode("both"), ["uno", "nano"]);
  assert.throws(() => boardIdsForMode("otro"), /valida/);
  assert.throws(() => boardIdsForMode("constructor"), /valida/);
});

test("envia solo los sensores asignados a cada placa con el protocolo existente", () => {
  assert.equal(serializeConfig(configForBoard(config, "uno")), "CONFIG,4,5,6,7,8,1,0,0,1,1");
  assert.equal(serializeConfig(configForBoard(config, "nano")), "CONFIG,4,5,6,7,8,0,1,1,0,0");
  assert.equal(config.enabled.pir, true);
  const disabled = structuredClone(config);
  disabled.enabled.pir = false;
  assert.equal(configForBoard(disabled, "nano").enabled.pir, false);
});

test("permite repetir un pin en placas distintas y rechaza duplicados en la misma", () => {
  const repeated = structuredClone(config);
  repeated.pirPin = repeated.hcEcho;
  for (const id of ["uno", "nano"]) assert.deepEqual(validateConfig(configForBoard(repeated, id)), []);
  repeated.radarPin = repeated.pirPin;
  assert.match(validateConfig(configForBoard(repeated, "nano"))[0], /repetido/);
});

test("espera muestras del mismo segundo y exporta una sola fila con ambas placas", () => {
  const samples = new BoardSamples(["uno", "nano"]);
  assert.equal(samples.add("uno", uno(), config.assignments), null);
  const row = samples.add("nano", nano(1008), config.assignments);
  assert.deepEqual([row.distanceCm, row.pir, row.radar, row.lux, row.sound], [42.5, 1, 0, 180.5, 0]);
  assert.equal(row.timeMs, 1008);
  assert.match(buildCsv([row]), /\r\n1008,42.5,1,0,180.5,0$/);
  assert.equal(samples.add("nano", nano(1008), config.assignments), null);
});

test("no mezcla segundos ni reutiliza una lectura faltante", () => {
  const samples = new BoardSamples(["uno", "nano"]);
  assert.equal(samples.add("uno", uno(1000), config.assignments), null);
  assert.equal(samples.add("nano", nano(2000), config.assignments), null);
  const row = samples.add("uno", uno(2002), config.assignments);
  assert.equal(row.timeMs, 2002);
  assert.equal(samples.add("nano", nano(1000), config.assignments), null);
});

test("conserva NA y usa la asignacion editada de un sensor", () => {
  const samples = new BoardSamples(["uno", "nano"]);
  const changed = structuredClone(config);
  changed.assignments.lux = "nano";
  changed.enabled.sound = false;
  const first = parseSampleLine("1000,32,NA,NA,NA,NA", configForBoard(changed, "uno").enabled);
  const second = parseSampleLine("1000,NA,0,1,81,NA", configForBoard(changed, "nano").enabled);
  samples.add("nano", second, changed.assignments);
  const row = samples.add("uno", first, changed.assignments);
  assert.equal(row.lux, 81);
  assert.equal(row.sound, null);
});

test("limita las muestras pendientes cuando una placa deja de enviar datos", () => {
  const samples = new BoardSamples(["uno", "nano"]);
  for (let second = 1; second <= 100; second += 1) samples.add("uno", uno(second * 1000), config.assignments);
  assert.equal(samples.pending.size, 3);
  assert.equal(samples.add("nano", nano(1000), config.assignments), null);
  assert.equal(samples.pending.size, 3);
  assert.equal(samples.add("nano", nano(100000), config.assignments).timeMs, 100000);
});

test("una sola placa conserva su fila original y rechaza muestras ajenas", () => {
  const samples = new BoardSamples(["nano"]);
  const row = nano();
  assert.equal(samples.add("nano", row, config.assignments), row);
  assert.throws(() => samples.add("uno", uno(), config.assignments), /fuera de la captura/);
});
