"""Trabajo saliente del líder. Los fallos en la nube quedan aislados del LAN."""
import json
import logging

from agente.reglas import Policy
from agente.servicios import Drive, download, upload
from modelo.pronostico import TOLERANCE_S

from .s3_store import dump
from .s3_wire import Proposal, epoch, stamp

log = logging.getLogger(__name__)


def export(runtime, term):
    settings, store = runtime.settings, runtime.store
    cursor = store.state("hf-cursor") or 0
    # Capacidad de lote suficiente para 10 min de ambos nodos y un margen para retrasos.
    rows = store.samples_after(cursor, limit=10000)
    if not rows:
        return
    real_rows = [row for _, row in rows if row["fuente"] == "real"]
    end = rows[-1][0]
    if runtime.term() != term:
        return
    if real_rows:
        content = "\n".join(dump(row) for row in real_rows).encode("utf-8") + b"\n"
        first = rows[0][1]
        path = f'lecturas/{settings.host}/{first["sesion"]}-{cursor + 1}-{end}.jsonl'
        latest = [row for row in store.samples("uno", since=runtime.wall() - 15, limit=100)
                  if row["fuente"] == "real"]
        files = {path: content, f"actual/{settings.host}.json": dump(latest).encode("utf-8")}
        if runtime.term() != term:
            return
        upload(settings.hf_repo, files, settings.hf_token, f"Telemetría {settings.host} hasta {end}")
    store.set_state("hf-cursor", end)


def build_reports(runtime):
    now = runtime.wall()
    store = runtime.store
    for _, row in store.events("decision", since=now - 86400 * 7, limit=1500):
        proposal = row["propuesta"]
        source_id = proposal["id"]
        if store.event_by_id("informe-generado", source_id):
            continue
        target = epoch(proposal["objetivo"])
        if now < target + TOLERANCE_S + 3:
            continue
        measured = next((sample["lecturas"]["distancia_cm"]
                         for sample in store.samples("uno", since=target, limit=180)
                         if epoch(sample["ts"]) <= target + TOLERANCE_S
                         and sample["fuente"] == proposal["fuente"]
                         and sample["lecturas"]["distancia_cm"] is not None), None)
        result = store.event_by_id("resultado", source_id)
        hour = row["ts"][:13].replace("-", "") + "Z"
        key = f"{runtime.settings.team}-{hour}-{source_id}"
        report = {
            "id": key, "decision": row, "resultado": result or {"resultado": "sin acuse"},
            "observado_cm": measured, "error_cm": abs(measured - proposal["previsto_cm"]) if measured else None,
            "acierto": measured < proposal.get("umbral_cm", runtime.policy.umbral_cm) if measured is not None else None,
            "generado": stamp(now),
        }
        store.report(key, report)
        store.event("informe-generado", source_id, now, {"id": key})


def sync_drive(runtime, client, term):
    data = client.request("read")
    policy = Policy.model_validate(data["politica"])
    if runtime.term() != term:
        return
    runtime.update_policy(policy, term)
    if data["decision"]:
        try:
            runtime.apply_proposal(Proposal.model_validate(data["decision"]))
        except ValueError:
            log.debug("Propuesta remota descartada")
    latest = runtime.store.events("decision", limit=1)
    if latest:
        proposal = latest[0][1]["propuesta"]
        key = proposal["id"]
        if (latest[0][1]["estado"] == "autorizada" and runtime.term() == term
                and epoch(proposal["expira"]) > runtime.wall() + 1
                and not runtime.store.event_by_id("drive-propuesta", key)):
            try:
                client.request("decision", decision=proposal)
            except ValueError:
                if epoch(proposal["expira"]) > runtime.wall():
                    raise
            else:
                runtime.store.event("drive-propuesta", key, runtime.wall(), {"id": key})
    for key, report in runtime.store.reports():
        if runtime.term() != term:
            return
        client.request("report", informe=report)
        runtime.store.report_synced(key)


def cloud_step(runtime, key, action):
    try:
        action()
    except Exception as error:
        # Los errores de HTTP pueden contener URLs, encabezados o rutas privadas.
        log.info("Servicio %s no disponible o inválido (%s)", key, type(error).__name__)
        runtime.cloud[key] = "sin conexión"
    else:
        runtime.cloud[key] = "disponible"


def run_cloud(runtime):
    settings = runtime.settings
    periods = {"drive": 4, "modelo": 60, "dataset": 600, "informes": 10}
    due = dict.fromkeys(periods, 0)
    last_term = None
    client = Drive(settings.drive_url, settings.drive_key) if settings.drive_url and settings.drive_key else None
    runtime.cloud.update(drive="sin configurar" if not client else "conectando",
                         modelo="sin configurar" if not settings.hf_repo else "conectando",
                         dataset="sin configurar" if not settings.hf_token else "conectando")

    def refresh_model():
        path = download(settings.hf_repo, "model.json", settings.hf_token)
        if runtime.term() == term:
            runtime.accept_model(json.loads(path.read_text(encoding="utf-8")))

    while not runtime.stop.wait(0.5):
        term = runtime.term()
        now = runtime.clock()
        if now >= due["informes"]:
            build_reports(runtime)
            due["informes"] = now + periods["informes"]
        if not term or settings.simulate:
            continue
        if term != last_term:
            due.update(drive=0, modelo=0, dataset=0)
            last_term = term
        jobs = [("drive", client, lambda: sync_drive(runtime, client, term)),
                ("modelo", settings.hf_repo, refresh_model),
                ("dataset", settings.hf_repo and settings.hf_token, lambda: export(runtime, term))]
        for key, enabled, action in jobs:
            if enabled and now >= due[key] and term == runtime.term():
                cloud_step(runtime, key, action)
                wait = periods[key] if runtime.cloud[key] == "disponible" else min(periods[key], 30)
                due[key] = runtime.clock() + wait
