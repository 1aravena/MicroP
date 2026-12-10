"""API y panel LAN. Entrada: python -m backend.solemne3."""
import argparse
import asyncio
from contextlib import ExitStack, asynccontextmanager
from hmac import compare_digest
import json
from pathlib import Path
import socket
from typing import Annotated

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from agente.reglas import Policy
from .s3_config import Settings
from .s3_runtime import Rejected, Runtime
from .s3_wire import Command, Id, Manual, Node, Proposal, Timestamp, Wire, epoch, stamp

ROOT = Path(__file__).resolve().parents[1]
Authorization = Annotated[str | None, Header()]


class PolicyTransfer(Wire):
    politica: Policy
    mandato: Id


def authorize(header, secret):
    if not secret or not header or not compare_digest(header.encode(), ("Bearer " + secret).encode()):
        raise HTTPException(401, "Credencial inválida")


def attempt(call, *args):
    try:
        return call(*args)
    except Rejected as error:
        raise HTTPException(409, str(error)) from error


def create_app(settings=None, runtime_factory=Runtime, start_workers=True):
    settings = settings or Settings.environment()

    @asynccontextmanager
    async def lifespan(app):
        runtime = runtime_factory(settings)
        app.state.runtime = runtime
        if start_workers:
            runtime.start()
        try:
            yield
        finally:
            runtime.close()

    app = FastAPI(title="MicroP · Solemne 3", lifespan=lifespan)
    app.mount("/frontend", StaticFiles(directory=ROOT / "frontend"), name="frontend")
    app.mount("/css", StaticFiles(directory=ROOT / "css"), name="estilos")
    app.mount("/js", StaticFiles(directory=ROOT / "js"), name="graficos")

    @app.get("/", include_in_schema=False)
    def panel():
        return FileResponse(ROOT / "frontend/index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/lecturas")
    def readings(nodo: Node | None = None, desde: Timestamp | None = None,
                 limite: Annotated[int, Query(ge=1, le=2000)] = 300):
        return app.state.runtime.store.samples(nodo, epoch(desde) if desde else 0, limite)

    @app.get("/api/estado")
    def state():
        return app.state.runtime.state()

    @app.get("/api/decisiones")
    def decisions(limite: Annotated[int, Query(ge=1, le=200)] = 30):
        store = app.state.runtime.store
        return [decision | {"resultado": store.event_by_id("resultado", decision["propuesta"]["id"])}
                for _, decision in store.events("decision", limit=limite)]

    @app.post("/api/actuador/{nombre}", status_code=202)
    def manual(nombre: str, order: Manual, authorization: Authorization = None):
        authorize(authorization, settings.manual_token)
        if nombre != "led":
            raise HTTPException(404, "Actuador desconocido")
        return attempt(app.state.runtime.manual, order)

    @app.get("/api/stream")
    async def stream(request: Request):
        async def snapshots():
            while not await request.is_disconnected():
                state = await asyncio.to_thread(app.state.runtime.state)
                yield "event: estado\ndata: " + json.dumps(state, ensure_ascii=False) + "\n\n"
                await asyncio.sleep(1)
        return StreamingResponse(snapshots(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/salud")
    def health():
        runtime = app.state.runtime
        try:
            with runtime.store.lock:
                database = runtime.store.db.execute("SELECT 1").fetchone()[0] == 1
        except Exception:
            database = False
        broker = runtime.backend_mqtt.subscribed.is_set()
        return {"backend": True, "broker": broker, "base": database,
                "cola_pendiente": bool(database and runtime.store.pending())}

    @app.post("/interno/concesion", include_in_schema=False)
    def grant(authorization: Authorization = None):
        authorize(authorization, settings.cluster_key)
        runtime = app.state.runtime
        if not runtime.arbiter:
            raise HTTPException(404)
        with runtime.actuation_lock:
            lease = runtime.arbiter.grant("pi") if runtime.backend_mqtt.subscribed.is_set() else None
        return {"mandato": lease.term if lease else None, "ts": stamp(runtime.wall())}

    @app.post("/interno/autorizar", include_in_schema=False)
    def reserve(order: Command, authorization: Authorization = None):
        authorize(authorization, settings.cluster_key)
        if order.maquina != "pi" or order.origen != "agente":
            raise HTTPException(403, "Origen no autorizado")
        attempt(app.state.runtime.reserve, order)
        return {"reservada": True}

    @app.post("/interno/manual", include_in_schema=False)
    def peer_manual(order: Manual, authorization: Authorization = None):
        authorize(authorization, settings.cluster_key)
        if settings.host != "pc":
            raise HTTPException(404)
        return attempt(app.state.runtime.manual, order)

    @app.post("/interno/politica", include_in_schema=False)
    def peer_policy(transfer: PolicyTransfer, authorization: Authorization = None):
        authorize(authorization, settings.cluster_key)
        runtime = app.state.runtime
        if not runtime.arbiter:
            raise HTTPException(404)
        with runtime.actuation_lock:
            lease = runtime.arbiter.active()
            if not lease or (lease.role, lease.term) != ("pi", transfer.mandato):
                raise HTTPException(409, "Mandato inactivo")
            runtime.store.set_state("politica", transfer.politica.model_dump())
            runtime.policy = transfer.politica
        return {"vigente": True}

    @app.post("/interno/propuesta", include_in_schema=False)
    def propose(proposal: Proposal, authorization: Authorization = None):
        authorize(authorization, settings.agent_token)
        return attempt(app.state.runtime.submit_local_proposal, proposal)

    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", action="append", help="Dirección de escucha. Se puede repetir")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    load_dotenv()
    hosts = args.host or ["127.0.0.1"]
    config = uvicorn.Config(create_app(), host=hosts[0], port=args.port, timeout_graceful_shutdown=5)
    server = uvicorn.Server(config)
    if len(hosts) == 1:
        server.run()
        return
    with ExitStack() as stack:
        listeners = [stack.enter_context(socket.create_server(
            (host, args.port), family=socket.AF_INET6 if ":" in host else socket.AF_INET
        )) for host in hosts]
        server.run(sockets=listeners)


if __name__ == "__main__":
    main()
