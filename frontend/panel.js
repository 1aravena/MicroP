import { SensorCharts } from "/js/charts.js";

const get = (id) => document.getElementById(id);
const write = (id, value) => { get(id).textContent = value; };
const number = new Intl.NumberFormat("es-CL", { maximumFractionDigits: 1 });
const charts = new SensorCharts({ timeMode: "received", sensors: ["hc"] });
const distance = (v) => v == null ? "—" : `${number.format(v)} cm`;
const time = (value) => new Date(value).toLocaleTimeString("es-CL");
const signal = (value) => value == null ? "—" : value ? "Alto" : "Bajo";
let chartBusy = false;
let lastHistory = 0;

function nodeTime(node) {
  if (!node.en_linea) return "Fuera de línea";
  return node.vigente ? `Vigente · ${time(node.muestra.ts)}` : "En línea · sin muestra vigente";
}

async function history() {
  if (chartBusy || Date.now() - lastHistory < 2000) return;
  chartBusy = true;
  try {
    const res = await fetch("/api/lecturas?nodo=uno&limite=600");
    if (!res.ok) return;
    const rows = await res.json();
    charts.setRows(rows.map(({ ts, lecturas, sesion }) => ({
      timeMs: Date.parse(ts), origin: "UNO", captureId: sesion, distanceCm: lecturas.distancia_cm,
    })));
    lastHistory = Date.now();
  } catch {
    // EventSource presenta el estado de conectividad de este backend.
  } finally {
    chartBusy = false;
  }
}

function dashboard(data) {
  const { uno, nano } = data.nodos;
  const u = uno.muestra?.lecturas;
  const n = nano.muestra?.lecturas;
  write("equipo", `${data.equipo} · Servidor ${data.servidor.toUpperCase()} · Modo ${data.modo}`);
  const leader = data.lider ? `Líder ${data.lider.toUpperCase()}` : "Sin líder confirmado";
  write("lider", data.liderazgo_local ? `${leader} (local)` : leader);
  const warnings = data.simulado ? ["Datos simulados", ...data.degradado] : data.degradado;
  get("avisos").dataset.degradado = String(warnings.length > 0);
  write("avisos", warnings.length ? warnings.join(" · ") : "Operación local disponible");
  write("distancia", distance(u?.distancia_cm));
  write("uno-vigencia", nodeTime(uno));
  write("sonido", `Sonido digital · ${signal(u?.sonido_digital)}`);
  write("nano-vigencia", nodeTime(nano));
  write("movimiento", `PIR · ${signal(n?.pir)} / Radar · ${signal(n?.radar)}`);
  write("led", !data.led ? "LED sin conexión" : data.led.encendido ? "LED encendido" : "LED apagado");
  const prediction = data.prediccion;
  write("pronostico", distance(prediction?.previsto_cm));
  write("pronostico-fecha", prediction
    ? `Horizonte ${prediction.horizonte_s} s · ${time(prediction.objetivo)}`
    : "Pronóstico no disponible");
  const last = data.ultima_decision;
  write("decision", last ? `${time(last.ts)} · ${last.estado} · ${last.motivo}` : "Sin decisiones registradas");
  write("resultado", data.ultimo_resultado ? `Orden ${data.ultimo_resultado.resultado}` : "");
  write("prioridad", data.manual_hasta && Date.parse(data.manual_hasta) > Date.now()
    ? `Control manual prioritario hasta ${time(data.manual_hasta)}`
    : "Prioridad de 10 min sobre el agente.");
  void history();
}

const stream = new EventSource("/api/stream");
stream.addEventListener("estado", ({ data }) => dashboard(JSON.parse(data)));
stream.onerror = () => {
  get("avisos").dataset.degradado = "true";
  write("avisos", "Panel desconectado del servidor. Reconectando…");
  for (const id of ["distancia", "pronostico", "led", "lider", "uno-vigencia", "nano-vigencia", "sonido", "movimiento", "pronostico-fecha"]) {
    write(id, "—");
  }
};

get("manual").addEventListener("submit", async (e) => {
  e.preventDefault();
  const action = e.submitter.value;
  const duration = get("duracion").valueAsNumber;
  if (!window.confirm(`¿Confirmas ${action} el LED?`)) return;
  const token = get("token").value;
  get("token").value = "";
  const buttons = [...get("manual").querySelectorAll("button")];
  for (const button of buttons) button.disabled = true;
  const id = typeof crypto.randomUUID === "function" ? crypto.randomUUID()
    : Array.from(crypto.getRandomValues(new Uint8Array(18)), (b) => b.toString(16).padStart(2, "0")).join("");
  try {
    const response = await fetch("/api/actuador/led", {
      method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ id, accion: action, duracion_s: duration, confirmar: true }),
    });
    const result = await response.json();
    write("manual-status", response.ok ? `Orden ${result.estado}. Consulta el estado del LED.`
      : typeof result.detail === "string" ? result.detail : "Solicitud inválida.");
  } catch {
    write("manual-status", "Sin confirmación. Consulta el estado del LED antes de reenviar.");
  } finally {
    for (const button of buttons) button.disabled = false;
  }
});
