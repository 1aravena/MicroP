from dataclasses import replace
from threading import Event

from fastapi.testclient import TestClient
import httpx
import pytest

from agente.reglas import decide
from backend.s3_cluster import Arbiter
from backend.s3_cloud import build_reports, sync_drive
from backend.s3_config import Settings
from backend.s3_runtime import Rejected, Runtime
from backend.s3_wire import Command, Heartbeat, Manual, NodeStatus, Sample, stamp
from backend.solemne3 import create_app
from modelo.pronostico import examples, fit, forecast, verify
from modelo.simular import rows
from puente.serial_mqtt import Frame


class Clock:
    seconds = 1000

    def __call__(self):
        return self.seconds

    def step(self, seconds):
        self.seconds += seconds


class FakeMqtt:
    def __init__(self, *args, **kwargs):
        self.connected = Event()
        self.connected.set()
        self.subscribed = Event()
        self.subscribed.set()
        self.messages = []

    def publish(self, *args, **kwargs):
        self.messages.append(args)
        return True

    def close(self):
        pass


def packet(node, now, seq=0):
    readings = {"distancia_cm": 30, "sonido_digital": False} if node == "uno" else {"pir": True, "radar": False}
    return Sample(nodo=node, sesion="s1", seq=seq, ts=stamp(now), fuente="real", lecturas=readings)


def feed(runtime, node, clock):
    payload = packet(node, clock())
    if node == runtime.settings.node:
        extras = {"led": False, "seguro": False} if node == "nano" else {}
        runtime.serial_sample("s1", Frame(seq=payload.seq, ms=100, lecturas=payload.lecturas, **extras))
    else:
        runtime.receive(runtime.topic(f"nodo/{node}/telemetria"), payload.model_dump_json().encode())
        status = NodeStatus(nodo=node, sesion="s1", en_linea=True, ts=payload.ts)
        runtime.receive(runtime.topic(f"nodo/{node}/estado"), status.model_dump_json().encode())


@pytest.fixture
def system(tmp_path):
    settings = Settings(db=tmp_path / "pc.sqlite", manual_token="operador", cluster_key="cluster")
    clock = Clock()
    factory = lambda config: Runtime(config, wall=clock, clock=clock, mqtt=FakeMqtt)
    app = create_app(settings, factory, start_workers=False)
    with TestClient(app) as client:
        runtime = app.state.runtime
        clock.step(15)
        runtime.tick_cluster()
        yield client, runtime, clock


def test_api_health_history_and_states(system):
    client, runtime, clock = system
    feed(runtime, "uno", clock)
    feed(runtime, "nano", clock)
    assert client.get("/api/salud").json() == {"backend": True, "broker": True, "base": True, "cola_pendiente": True}
    assert client.get("/api/estado").json()["lider"] == "pc"
    assert client.get("/api/estado").json()["nodos"]["uno"]["vigente"]
    assert len(client.get("/api/lecturas?nodo=uno").json()) == 1
    assert client.get("/api/lecturas", params={"desde": stamp(clock() + 1)}).json() == []
    assert client.get("/api/lecturas?nodo=invalido").status_code == 422
    assert client.get("/api/decisiones").json() == []
    clock.step(13)
    state = client.get("/api/estado").json()
    assert not state["nodos"]["uno"]["en_linea"]
    assert state["nodos"]["uno"]["muestra"] is None
    assert state["prediccion"] is None
    assert client.get("/api/lecturas?nodo=uno").json()[0]["lecturas"]["distancia_cm"] == 30
    assert client.get("/").status_code == 200


def test_manual_token_idempotency_and_priority(system):
    client, runtime, clock = system
    feed(runtime, "uno", clock)
    feed(runtime, "nano", clock)
    route = "/api/actuador/led"
    body = {"id": "m1", "accion": "encender", "confirmar": True, "duracion_s": 4}
    assert client.post(route, json=body).status_code == 401
    token = {"Authorization": "Bearer operador"}
    assert client.post(route, json=body | {"confirmar": False}, headers=token).status_code == 422
    assert client.post(route, json=body, headers=token).status_code == 202
    assert client.post(route, json=body, headers=token).json()["estado"] == "ya registrada"
    assert client.post(route, json=body | {"accion": "apagar"}, headers=token).status_code == 409
    assert len([row for row in runtime.backend_mqtt.messages if row[0].endswith("/cmd")]) == 1
    assert runtime.store.state("manual_hasta") == stamp(clock() + 600)
    with pytest.raises(Rejected, match="prioritario"):
        runtime.check_frequency(clock())


def test_failover_failback_and_old_command_is_fenced(system):
    _, runtime, clock = system
    feed(runtime, "nano", clock)
    prior = runtime.term()
    runtime.manual(Manual(id="m1", accion="encender", duracion_s=4, confirmar=True))
    command = Command.model_validate(runtime.store.event_by_id("reserva", "m1"))
    assert runtime.arbiter.grant("pi") is None
    runtime.tick_cluster()
    grant = runtime.arbiter.grant("pi")
    assert grant.term != prior
    assert runtime.begin_delivery(command, "s1", 0.01) == (None, 0)
    clock.step(14.99)
    assert runtime.arbiter.grant("pc") is None
    clock.step(0.02)
    runtime.tick_cluster()
    assert runtime.term() not in {None, prior, grant.term}


def test_leader_arbiter_restart_quarantines_old_leases():
    clock = Clock()
    arbiter = Arbiter(clock=clock)
    assert arbiter.grant("pi") is None
    clock.step(15)
    old = arbiter.grant("pi")
    new = Arbiter(clock=clock)
    clock.step(14.99)
    assert new.grant("pc") is None
    clock.step(0.02)
    assert old.until < clock()
    assert new.grant("pi").term != old.term


def test_two_backends_transfer_authority_over_http(system, tmp_path, monkeypatch):
    pc_client, pc, clock = system
    assert pc_client.post("/interno/concesion").status_code == 401

    def factory(config):
        return Runtime(config, wall=lambda: clock() - 12, clock=clock, mqtt=FakeMqtt)

    config = replace(pc.settings, host="pi", db=tmp_path / "pi.sqlite")
    app = create_app(config, factory, start_workers=False)
    with TestClient(app), monkeypatch.context() as scoped:
        pi = app.state.runtime
        scoped.setattr(pi, "peer", pc_client)
        pi.tick_cluster()
        pc.tick_cluster()
        pi.tick_cluster()
        original = pi.term()
        assert original and not pc.term()
        assert pi.is_recent(stamp(clock())) and abs(pi.wall() - clock()) < 0.01
        assert pc.state()["lider"] == "pi"
        feed(pc, "uno", clock)
        assert pc.state()["nodos"]["uno"]["vigente"]
        clock.step(15.1)
        pc.tick_cluster()
        assert pc.term() and not pi.term()
        assert pc.state()["nodos"]["uno"]["muestra"] is None
        assert pc.state()["prediccion"] is None
        pi.tick_cluster()
        assert not pi.term()
        pc.tick_cluster()
        pi.tick_cluster()
        assert pi.term() and pi.term() != original and not pc.term()


def test_pi_leads_locally_after_pc_loss_and_gives_way_on_return(system, tmp_path):
    pc_client, pc, clock = system
    config = replace(pc.settings, host="pi", db=tmp_path / "pi.sqlite")
    factory = lambda settings: Runtime(settings, wall=clock, clock=clock, mqtt=FakeMqtt)
    app = create_app(config, factory, start_workers=False)
    with TestClient(app) as pi_client:
        pi = app.state.runtime
        def contact_pc(request):
            reply = pc_client.post(request.url.path, content=request.content, headers=dict(request.headers))
            return httpx.Response(reply.status_code, content=reply.content)

        transport = httpx.MockTransport(contact_pc)
        pi.peer.close()
        pi.peer = httpx.Client(transport=transport)
        pi.tick_cluster()
        assert not pi.term()
        heartbeat = Heartbeat(maquina="pc", mandato=pc.term(), ts=stamp(clock()))

        def no_link(request):
            raise httpx.ConnectError("USB desconectado", request=request)

        pi.peer.close()
        pi.peer = httpx.Client(transport=httpx.MockTransport(no_link))
        messages_before_cut = list(pi.backend_mqtt.messages)
        clock.step(12)
        pi.tick_cluster()
        pi.receive(pi.topic("cluster/lider"), heartbeat.model_dump_json().encode())
        assert not pi_client.get("/api/estado").json()["liderazgo_local"]
        clock.step(3)
        pi.tick_cluster()
        feed(pi, "uno", clock)
        state = pi_client.get("/api/estado").json()
        assert state["lider"] == "pi" and state["liderazgo_local"]
        assert state["nodos"]["uno"]["vigente"] and state["led"] is None
        assert pi_client.get("/").status_code == 200
        prediction = {"actual_cm": 57, "previsto_cm": 23, "observado": stamp(clock()),
                      "objetivo": stamp(clock() + 20), "horizonte_s": 20, "modelo": "v1", "fuente": "real"}
        proposal = decide("eqC", prediction, pi.policy, clock())
        pi.remember_isolated_proposal(proposal)
        pi.remember_isolated_proposal(proposal)
        recorded, = pi_client.get("/api/decisiones").json()
        assert recorded["estado"] == "rechazada" and recorded["propuesta"]["id"] == proposal.id
        assert not pi.store.event_by_id("reserva", proposal.id)
        assert not pi.term() and pi.backend_mqtt.messages == messages_before_cut
        manual = {"id": "aislado", "accion": "encender", "duracion_s": 4, "confirmar": True}
        token = {"Authorization": "Bearer operador"}
        assert pi_client.post("/api/actuador/led", json=manual, headers=token).status_code == 409

        # The PC may have been on the whole time. Only its grant controls the Nano.
        pc.tick_cluster()
        assert pc.term()
        pi.peer.close()
        pi.peer = httpx.Client(transport=transport)
        pi.tick_cluster()
        assert not pi.isolated_leader()
        pc.tick_cluster()
        pi.tick_cluster()
        assert pi.term() and not pc.term()
        state = pi_client.get("/api/estado").json()
        assert state["lider"] == "pi" and not state["liderazgo_local"]

        class Drive:
            def request(self, operation, **payload):
                assert operation == "read", "Una propuesta rechazada no se republica"
                return {"politica": pi.policy.model_dump(), "decision": None}

        sync_drive(pi, Drive(), pi.term())


def test_old_and_duplicate_order_are_discarded(system):
    _, runtime, clock = system
    feed(runtime, "nano", clock)
    order = Manual(id="m2", accion="apagar", duracion_s=4, confirmar=True)
    runtime.manual(order)
    command = Command.model_validate(runtime.store.event_by_id("reserva", "m2"))
    assert runtime.begin_delivery(command, "s1", .01)[0] is not None
    assert runtime.begin_delivery(command, "s1", .01)[0] is None
    runtime.manual(order.model_copy(update={"id": "m3"}))
    expired = Command.model_validate(runtime.store.event_by_id("reserva", "m3"))
    clock.step(6)
    assert runtime.begin_delivery(expired, "s1", .01) == (None, 0)
    assert runtime.store.event_by_id("resultado", "m3")["resultado"] == "descartada"


def test_queue_survives_process_and_ingress_is_deduplicated(tmp_path):
    settings = Settings(host="pi", db=tmp_path / "pi.sqlite")
    clock = Clock()
    runtime = Runtime(settings, wall=clock, clock=clock, mqtt=FakeMqtt)
    feed(runtime, "uno", clock)
    runtime.close()
    reopened = Runtime(settings, wall=clock, clock=clock, mqtt=FakeMqtt)
    try:
        item = reopened.store.pending()
        for _ in range(2):
            reopened.receive(item["topic"], item["payload"].encode())
        assert len(reopened.store.samples("uno")) == 1
        reopened.store.uploaded(item["cursor"])
        assert reopened.store.pending() is None
    finally:
        reopened.close()


def test_model_gate_temporal_and_last_good(system):
    _, runtime, clock = system
    data = list(rows())
    artifact = fit(data, 20, "simulada", now=clock())
    approved = verify(artifact, 20, "simulada")
    cutoff = approved["metricas"]["corte"]
    assert cutoff
    for timestamp, observed, *_ in examples(data, 20, "simulada"):
        assert abs(observed - timestamp - 20) < 0.001
    with pytest.raises(ValueError, match="Procedencia"):
        runtime.accept_model(artifact)
    simulator = Runtime(replace(runtime.settings, db=runtime.settings.db.with_name("sim.sqlite"), simulate=True),
                        wall=clock, clock=clock, mqtt=FakeMqtt)
    try:
        simulator.accept_model(artifact)
        modified = artifact | {"sha256": "0" * 64}
        with pytest.raises(ValueError, match="hash"):
            simulator.accept_model(modified)
        assert simulator.model == approved
        older = fit(data, 20, "simulada", now=clock() - 1)
        with pytest.raises(ValueError, match="anterior"):
            simulator.accept_model(older)
    finally:
        simulator.close()


def test_persistence_wins_tie():
    constant = [row | {"lecturas": {"distancia_cm": 40, "sonido_digital": False}} for row in rows()]
    artifact = fit(constant, 20, "simulada")
    assert artifact["modelo"]["metricas"]["mae_modelo_cm"] == 0
    assert artifact["modelo"]["metricas"]["mae_persistencia_cm"] == 0
    with pytest.raises(ValueError, match="persistencia"):
        verify(artifact, 20, "simulada")


def test_model_filters_background_echo_in_training_and_forecast():
    start = 1780000000
    data = []
    for row in rows(seconds=100, start=start):
        distance = 85 if row["seq"] % 29 == 0 else 40
        data.append(row | {"lecturas": {"distancia_cm": distance, "sonido_digital": False}})
    artifact = fit(data, 20, "simulada", filtrar_ecos=True)
    model = verify(artifact, 20, "simulada")
    assert model["schema"] == 2
    at = start + 290 / 5
    prediction = forecast(data[:291], model, at)
    assert prediction["actual_cm"] == 85
    assert prediction["previsto_cm"] == pytest.approx(40)


def test_rules_match_when_llm_is_unavailable(system):
    _, runtime, clock = system
    prediction = {"actual_cm": 57, "previsto_cm": 23, "observado": stamp(clock()),
                  "objetivo": stamp(clock() + 20), "horizonte_s": 20, "modelo": "v1", "fuente": "real"}

    attempts = []

    def invalid_key(reason):
        attempts.append(reason)
        raise PermissionError("Credencial del LLM rechazada")

    local = decide("eqC", prediction, runtime.policy, clock())
    assert local == decide("eqC", prediction, runtime.policy, clock(), llm=invalid_key)
    assert attempts == [local.motivo]
    assert local.accion == "encender"
    assert decide("eqC", prediction, runtime.policy, clock() + 21) is None


def test_actuation_and_drive_report_recover_after_internet_cut(system):
    _, runtime, clock = system
    training = [row | {"fuente": "real"} for row in rows()]
    runtime.accept_model(fit(training, runtime.settings.horizon, "real", now=clock()))
    for elapsed, seq, distance in ((2, 0, 90), (0, 1, 57)):
        sample = Sample(nodo="uno", sesion="s1", seq=seq, ts=stamp(clock() - elapsed),
                        fuente="real", lecturas={"distancia_cm": distance, "sonido_digital": False})
        runtime.receive(runtime.topic("nodo/uno/telemetria"), sample.model_dump_json().encode())
    status = NodeStatus(nodo="uno", sesion="s1", en_linea=True, ts=sample.ts)
    runtime.receive(runtime.topic("nodo/uno/estado"), status.model_dump_json().encode())
    feed(runtime, "nano", clock)
    prediction = runtime.prediction()
    assert prediction["actual_cm"] == 57 and prediction["previsto_cm"] < runtime.policy.umbral_cm
    proposal = decide("eqC", prediction, runtime.policy, clock())
    assert runtime.apply_proposal(proposal)["estado"] == "autorizada"
    command = Command.model_validate(runtime.store.event_by_id("reserva", proposal.id))
    runtime.receive_command(runtime.topic("actuador/led/cmd"), command.model_dump_json().encode())

    class Device:
        def write(self, message):
            self.frame = message

    nano = Device()
    runtime.bridge.session = "s1"
    runtime.bridge.deliver(nano, (0, 100, 0), 0.01)
    assert nano.frame.startswith(f"C {proposal.id} ".encode())
    assert nano.frame.endswith(b"4000 1\n")
    runtime.bridge.frame(f'{{"orden":"{proposal.id}","ok":true}}'.encode(), None)
    assert runtime.store.event_by_id("resultado", proposal.id)["resultado"] == "aplicada"
    clock.step(20)
    runtime.store.put_sample(packet("uno", clock(), seq=2))
    clock.step(5)
    runtime.tick_cluster()
    build_reports(runtime)
    assert len(runtime.store.reports()) == 1
    key, report = runtime.store.reports()[0]
    assert report["acierto"] and report["error_cm"] == abs(30 - proposal.previsto_cm)

    class Drive:
        online = False
        writes = []

        def request(self, operation, **payload):
            if not self.online:
                raise ConnectionError("sin internet")
            if operation == "read":
                return {"politica": runtime.policy.model_dump(), "decision": None}
            self.writes.append(payload["informe"]["id"])

    drive = Drive()
    with pytest.raises(ConnectionError):
        sync_drive(runtime, drive, runtime.term())
    assert runtime.store.reports()[0][0] == key
    drive.online = True
    sync_drive(runtime, drive, runtime.term())
    assert drive.writes == [key] and not runtime.store.reports()
