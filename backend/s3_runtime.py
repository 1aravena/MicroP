"""Coordina la adquisición, los dos brokers, la autoridad y el panel."""
import json
import logging
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, RLock, Thread
from time import monotonic, time

import httpx
from pydantic import ValidationError

from agente.reglas import Policy, decide
from modelo.pronostico import forecast, verify
from puente.mqtt import Mqtt
from puente.serial_mqtt import SerialBridge

from .s3_cluster import Arbiter, BEAT_S, LEASE_S, Lease
from .s3_store import Store
from .s3_wire import (Command, Decision, FRESH_S, Heartbeat, LedState, NodeStatus,
                      OFFLINE_S, Proposal, Sample, SampleAck, epoch, stamp)

log = logging.getLogger(__name__)
POLICY_PATH = Path(__file__).resolve().parents[1] / "agente/Agente_eqXX/politicas.json"


class Rejected(ValueError):
    pass


class PeerUnavailable(Rejected):
    pass


class Runtime:
    def __init__(self, settings, wall=time, clock=monotonic, mqtt=Mqtt):
        self.settings = settings
        self.system_wall, self.clock = wall, clock
        self.clock_offset = 0.0
        self.store = Store(settings.db)
        self.stop = Event()
        self.actuation_lock = RLock()
        self.decision_lock = RLock()
        self.model_lock = RLock()
        self.replication_lock = RLock()
        self.replica_received = Event()
        self.awaiting_replica = None
        self.replica_acks = Queue(maxsize=256)
        self.arbiter = Arbiter(settings.prefer_pc, clock) if settings.host == "pc" else None
        self.lease = None
        self.last_pc_contact = clock()
        self.local_sample = None
        self.led = None
        self.policy = Policy.model_validate_json(POLICY_PATH.read_bytes())
        cached = self.store.state("politica")
        if cached:
            self.policy = Policy.model_validate(cached)
        self.model = None
        artifact = self.store.state("modelo")
        if artifact:
            try:
                self.accept_model(artifact)
            except ValueError:
                log.warning("Caché de modelo inválida")
        self.cloud = {}
        self.bridge = SerialBridge(self)
        node = settings.node
        will = NodeStatus(nodo=node, sesion="will", en_linea=False, ts=None)
        command_subscription = self.topic("actuador/led/cmd") if node == "nano" else None
        self.node_mqtt = mqtt(settings, node, settings.node_password,
                              self.receive_command if command_subscription else None, command_subscription,
                              will=(self.topic(f"nodo/{node}/estado"), will.model_dump_json()))
        self.backend_mqtt = mqtt(settings, "backend", settings.backend_password, self.receive, self.topic("#"))
        self.agent_mqtt = mqtt(settings, "agente", settings.agent_password)
        self.clients = [self.node_mqtt, self.backend_mqtt, self.agent_mqtt]
        self.peer = httpx.Client(timeout=1.3, trust_env=False)
        self.workers = []

    def topic(self, relative):
        return f"{self.settings.root}/{relative}"

    def wall(self):
        return self.system_wall() + self.clock_offset

    def start(self):
        from .s3_cloud import run_cloud
        for client in self.clients:
            client.start()
        self.bridge.start()
        for name, target in (("cola", self.flush), ("acuses", self.ack_loop), ("líder", self.cluster_loop),
                             ("nube", lambda: run_cloud(self)), ("reglas", self.rules_loop)):
            worker = Thread(target=target, name=name)
            worker.start()
            self.workers.append(worker)

    def close(self):
        self.stop.set()
        self.bridge.close()
        for worker in self.workers:
            worker.join()
        for client in self.clients:
            client.close()
        self.peer.close()
        self.store.close()

    def publish(self, mqtt, topic, value, retain=False, expiry=None):
        return mqtt.publish(self.topic(topic), value.model_dump_json(), retain=retain, expiry=expiry)

    def receive(self, topic, payload):
        if len(payload) > 8192 or not topic.startswith(self.topic("")):
            return
        parts = topic[len(self.topic("")):].split("/")
        try:
            if len(parts) == 3 and parts[0] == "nodo" and parts[1] in {"uno", "nano"}:
                if parts[2] == "telemetria":
                    sample = Sample.model_validate_json(payload)
                    if (sample.nodo == parts[1] and epoch(sample.ts) <= self.wall() + 2 and
                            (sample.fuente == "real" or self.settings.simulate)):
                        self.store.put_sample(sample)
                        if sample.nodo != self.settings.node:
                            self.queue_replica_ack(sample)
                if parts[2] == "estado":
                    status = NodeStatus.model_validate_json(payload)
                    if status.nodo == parts[1]:
                        self.store.set_state("/".join(parts), status.model_dump())
                if parts[2] == "acuse" and parts[1] == self.settings.node:
                    ack = SampleAck.model_validate_json(payload)
                    with self.replication_lock:
                        if ack == self.awaiting_replica:
                            self.replica_received.set()
            elif parts == ["cluster", "lider"]:
                heartbeat = Heartbeat.model_validate_json(payload)
                if self.is_recent(heartbeat.ts, LEASE_S - 1):
                    if heartbeat.maquina == "pc" and not self.arbiter:
                        # A retained heartbeat counts from its send time, even on reconnect.
                        seen = self.clock() - max(0, self.wall() - epoch(heartbeat.ts))
                        self.last_pc_contact = max(self.last_pc_contact, seen)
                    self.store.set_state("lider", heartbeat.model_dump())
            elif parts == ["cluster", "modelo"]:
                self.accept_model(json.loads(payload))
            elif parts == ["actuador", "led", "estado"]:
                state = LedState.model_validate_json(payload)
                previous = self.store.state("led")
                if not previous or epoch(state.ts) >= epoch(previous["ts"]):
                    self.store.set_state("led", state.model_dump())
                if state.orden and state.resultado:
                    self.store.event("resultado", state.orden, epoch(state.ts), state.model_dump())
            elif parts == ["agente", "decision"]:
                decision = Decision.model_validate_json(payload)
                self.store.event("decision", decision.propuesta.id, epoch(decision.ts), decision.model_dump())
            elif parts == ["actuador", "led", "cmd"]:
                command = Command.model_validate_json(payload)
                self.store.event("mqtt-orden", command.id, self.wall(), command.model_dump())
                if not self.arbiter and command.origen == "manual" and self.wall() < epoch(command.expira):
                    until = stamp(epoch(command.expira) + 594)
                    if until > (self.store.state("manual_hasta") or ""):
                        self.store.set_state("manual_hasta", until)
        except (ValueError, ValidationError):
            log.warning("MQTT inválido en %s", topic)

    def queue_replica_ack(self, sample):
        try:
            self.replica_acks.put_nowait(SampleAck(nodo=sample.nodo, sesion=sample.sesion, seq=sample.seq))
        except Full:
            # El equipo emisor conserva la fila hasta recibir su acuse; la repetirá.
            log.warning("Cola de acuses MQTT llena")

    def ack_loop(self):
        while not self.stop.is_set():
            try:
                ack = self.replica_acks.get(timeout=0.1)
            except Empty:
                continue
            self.publish(self.backend_mqtt, f"nodo/{ack.nodo}/acuse", ack, expiry=10)

    def receive_command(self, topic, payload):
        if topic != self.topic("actuador/led/cmd") or len(payload) > 8192:
            return
        try:
            command = Command.model_validate_json(payload)
            if (self.wall() >= epoch(command.expira) and
                    self.store.event_by_id("reserva", command.id) == command.model_dump()):
                self.serial_ack(self.bridge.session, command.id, False)
            elif self.wall() < epoch(command.expira):
                self.bridge.orders.put_nowait(command)
        except Full:
            log.warning("Cola de órdenes serie llena")
        except (ValueError, ValidationError):
            log.warning("Orden MQTT con esquema inválido")

    def serial_sample(self, session, frame):
        now, node = self.wall(), self.settings.node
        sample = Sample(nodo=node, sesion=session, seq=frame.seq, ts=stamp(now), lecturas=frame.lecturas,
                        fuente="real")
        self.store.put_sample(sample, self.topic(f"nodo/{node}/telemetria"))
        self.local_sample = sample
        if node == "nano":
            self.led = LedState(sesion=session, ts=sample.ts, encendido=frame.led, seguro=frame.seguro)
            self.store.set_state("led", self.led.model_dump())

    def serial_offline(self, session):
        self.local_sample = None
        self.store.set_state(f"nodo/{self.settings.node}/estado", NodeStatus(
            nodo=self.settings.node, sesion=session, en_linea=False, ts=stamp(self.wall())).model_dump())

    def serial_ack(self, session, key, ok):
        led = self.led
        command = self.store.event_by_id("reserva", key)
        if not command:
            return
        result = {True: "aplicada", False: "descartada", None: "sin_confirmar"}[ok]
        state = LedState(sesion=session, ts=stamp(self.wall()), seguro=led.seguro if led and not ok else False,
                         encendido=(command["accion"] == "encender") if ok else bool(led and led.encendido),
                         orden=key, resultado=result)
        self.store.event("resultado", key, self.wall(), state.model_dump())
        self.store.set_state(f"acuse:{key}", state.model_dump())

    def flush(self):
        next_status = 0
        while not self.stop.is_set():
            if self.clock() >= next_status:
                self.publish_status()
                next_status = self.clock() + 2
            pending = self.store.pending()
            if pending and self.flush_sample(pending):
                continue
            self.stop.wait(0.1)

    def flush_sample(self, pending):
        if not self.node_mqtt.connected.is_set():
            return False
        sample = Sample.model_validate_json(pending["payload"])
        with self.replication_lock:
            self.awaiting_replica = SampleAck(nodo=sample.nodo, sesion=sample.sesion, seq=sample.seq)
            self.replica_received.clear()
        local_ack = self.node_mqtt.publish(pending["topic"], pending["payload"])
        if local_ack and self.replica_received.wait(0.8):
            self.store.uploaded(pending["cursor"])
            return True
        return False

    def publish_status(self):
        node = self.settings.node
        sample = self.local_sample
        online = bool(sample and self.is_recent(sample.ts, FRESH_S))
        status = NodeStatus(nodo=node, sesion=sample.sesion if sample else self.bridge.session,
                            en_linea=online, ts=stamp(self.wall()))
        self.publish(self.node_mqtt, f"nodo/{node}/estado", status, retain=True)
        if self.led and online:
            self.publish(self.node_mqtt, "actuador/led/estado", self.led, retain=True)
        if node == "nano":
            for _, result in reversed(self.store.events("resultado", self.wall() - 3600, limit=200)):
                key = result["orden"]
                if self.store.state(f"acuse:{key}") and self.publish(
                    self.node_mqtt, "actuador/led/estado", LedState.model_validate(result), retain=False
                ):
                    self.store.set_state(f"acuse:{key}", None)

    def request_pc(self, path, payload):
        if not self.settings.cluster_key:
            raise Rejected("CLUSTER_KEY sin configurar")
        try:
            response = self.peer.post(self.settings.pc_url + path, json=payload,
                                      headers={"Authorization": "Bearer " + self.settings.cluster_key})
        except httpx.RequestError as error:
            raise PeerUnavailable("Árbitro PC no disponible") from error
        try:
            data = response.json()
        except ValueError as error:
            raise Rejected("Respuesta inválida del árbitro") from error
        if response.is_success:
            return data
        detail = data.get("detail") if isinstance(data, dict) else None
        raise Rejected(detail if isinstance(detail, str) else "El árbitro rechazó la solicitud")

    def cluster_loop(self):
        while not self.stop.is_set():
            began = self.clock()
            self.tick_cluster()
            self.stop.wait(max(0, BEAT_S - (self.clock() - began)))

    def tick_cluster(self):
        if not self.backend_mqtt.subscribed.is_set():
            self.lease = None
            return
        start = self.clock()
        if self.arbiter:
            with self.actuation_lock:
                if self.lease and self.arbiter.yield_pc(self.lease.term):
                    self.lease = None
                    return
                self.lease = self.arbiter.grant("pc")
        else:
            sent_at = self.system_wall()
            try:
                data = self.request_pc("/interno/concesion", {})
                mandate = data.get("mandato") if isinstance(data, dict) else None
                self.lease = Lease("pi", mandate, start + LEASE_S - 1) if isinstance(mandate, str) else None
            except PeerUnavailable:
                # An unreachable peer does not revoke a grant already in force.
                pass
            except Rejected:
                self.lease = None
                self.last_pc_contact = max(self.last_pc_contact, start)
            else:
                self.last_pc_contact = max(self.last_pc_contact, start)
                elapsed = self.clock() - start
                if isinstance(data, dict) and data.get("ts") and elapsed <= 1:
                    try:
                        self.clock_offset = epoch(data["ts"]) - (sent_at + elapsed / 2)
                    except ValueError:
                        log.warning("Hora inválida recibida del árbitro")
        term = self.term()
        if term:
            heartbeat = Heartbeat(maquina=self.settings.host, mandato=term, ts=stamp(self.wall()))
            self.store.set_state("lider", heartbeat.model_dump())
            self.publish(self.backend_mqtt, "cluster/lider", heartbeat, retain=True, expiry=LEASE_S)
            artifact = self.store.state("modelo")
            if artifact and self.term() == term:
                self.backend_mqtt.publish(self.topic("cluster/modelo"), json.dumps(artifact), retain=True)

    def term(self):
        lease = self.lease
        if not lease or self.clock() >= lease.until or not self.backend_mqtt.subscribed.is_set():
            return None
        if self.arbiter and self.arbiter.active() != lease:
            return None
        return lease.term

    def isolated_leader(self):
        # Without a witness, a peer failure and a broken USB link look identical.
        # The Pi can lead its local panel, while a PC grant still fences shared work.
        return (not self.arbiter and bool(self.settings.cluster_key) and
                self.backend_mqtt.subscribed.is_set() and not self.term() and
                self.clock() - self.last_pc_contact >= LEASE_S)

    def nano_keepalive(self):
        return bool(self.arbiter and self.arbiter.active() and self.node_mqtt.connected.is_set())

    def is_recent(self, ts, age=FRESH_S):
        return bool(ts and -2 <= self.wall() - epoch(ts) <= age)

    def node(self, name):
        if name == self.settings.node:
            sample = self.local_sample
            online = bool(sample and self.is_recent(sample.ts, OFFLINE_S))
            row = sample.model_dump() if sample else None
        else:
            rows = self.store.samples(name, since=self.wall() - OFFLINE_S, limit=1)
            row = rows[-1] if rows else None
            status = self.store.state(f"nodo/{name}/estado")
            online = bool(row and status and status["en_linea"] and status["sesion"] == row["sesion"]
                          and self.is_recent(status["ts"], OFFLINE_S) and self.is_recent(row["ts"], OFFLINE_S))
        current = bool(online and row and self.is_recent(row["ts"]))
        return {"en_linea": online, "vigente": current, "muestra": row if current else None}

    def prediction(self, uno=None):
        uno = self.node("uno") if uno is None else uno
        if not self.model or not uno["muestra"] or uno["muestra"]["lecturas"]["distancia_cm"] is None:
            return None
        return forecast(self.store.samples("uno", since=self.wall() - FRESH_S - 4, limit=120),
                        self.model, self.wall())

    def accept_model(self, artifact):
        source = "simulada" if self.settings.simulate else "real"
        model = verify(artifact, self.settings.horizon, source)
        with self.model_lock:
            if self.model:
                if model["version"] < self.model["version"]:
                    raise ValueError("Versión anterior al modelo instalado")
                if model["version"] == self.model["version"]:
                    if model != self.model:
                        raise ValueError("Contenido distinto con la misma versión")
                    return
            self.store.set_state("modelo", artifact)
            self.model = model

    def state(self):
        nodes = {name: self.node(name) for name in ("uno", "nano")}
        leader = self.store.state("lider")
        active = self.arbiter.active() if self.arbiter else None
        leader_role = active.role if active else None
        isolated = self.isolated_leader()
        if not self.arbiter:
            if self.term() or isolated:
                leader_role = "pi"
            elif leader and leader["maquina"] == "pc" and self.is_recent(leader["ts"], LEASE_S - 1):
                leader_role = "pc"
        led = self.store.state("led")
        sample = nodes["nano"]["muestra"]
        if not (sample and led and sample["sesion"] == led["sesion"] and self.is_recent(led["ts"])):
            led = None
        decisions = self.store.events("decision", limit=1)
        recent = decisions[0][1] if decisions else None
        result = self.store.event_by_id("resultado", recent["propuesta"]["id"]) if recent else None
        reasons = [f"{key.upper()} sin dato vigente" for key, node in nodes.items() if not node["vigente"]]
        if not self.backend_mqtt.subscribed.is_set():
            reasons.append("Broker sin conexión")
        if isolated:
            reasons.append("PC sin contacto. Liderazgo local en Pi, sin control del LED ni sincronización")
        elif not leader_role:
            reasons.append("Sin autoridad de control")
        if not self.model:
            reasons.append("Sin modelo válido")
        prediction = self.prediction(nodes["uno"])
        if self.model and not prediction:
            reasons.append("Pronóstico suspendido")
        if not led or led["seguro"]:
            reasons.append("LED fuera de línea" if not led else "LED en modo seguro")
        if any(value == "sin conexión" for value in tuple(self.cloud.values())):
            reasons.append("Nube sin conexión. Reglas y caché local")
        return {
            "equipo": self.settings.team, "servidor": self.settings.host, "lider": leader_role,
            "liderazgo_local": isolated,
            "nodos": nodes, "led": led, "prediccion": prediction, "ultima_decision": recent,
            "ultimo_resultado": result, "degradado": reasons, "politica": self.policy.model_dump(),
            "manual_hasta": self.store.state("manual_hasta"), "modo": "reglas",
            "simulado": self.settings.simulate, "nube": dict(self.cloud),
        }

    def update_policy(self, policy, term):
        if self.term() != term:
            raise Rejected("La concesión cambió antes de adoptar la política")
        if not self.arbiter:
            self.request_pc("/interno/politica", {"politica": policy.model_dump(), "mandato": term})
        self.store.set_state("politica", policy.model_dump())
        self.policy = policy

    def reserve(self, command):
        """El PC compara el mandato y serializa la prioridad entre todas las órdenes."""
        with self.actuation_lock:
            active = self.arbiter.active() if self.arbiter else None
            now = self.wall()
            if not active or (active.role, active.term) != (command.maquina, command.mandato):
                raise Rejected("Mandato de liderazgo inactivo")
            if not 0.2 <= epoch(command.expira) - now <= 10:
                raise Rejected("Orden vencida o demasiado lejana")
            if not self.node("nano")["vigente"] or not self.node_mqtt.subscribed.is_set():
                raise Rejected("Nano o su broker fuera de línea")
            if self.store.event_by_id("reserva", command.id):
                raise Rejected("Orden repetida")
            if command.origen == "agente":
                if not self.distance_available():
                    raise Rejected("Distancia fuera de línea")
                if command.accion not in self.policy.permitidas or command.duracion_s != self.policy.duracion_s:
                    raise Rejected("Acción o duración fuera de política")
                self.check_frequency(now)
            self.store.reserve_command(command, now, stamp(now + 600))

    def check_frequency(self, now, event_type="frecuencia"):
        manual = self.store.state("manual_hasta")
        if manual and epoch(manual) > now:
            raise Rejected("Control manual prioritario")
        events = self.store.events(event_type, since=now - 3600, limit=30)
        if len(events) >= min(self.policy.max_acciones_hora, self.policy.max_alertas_hora):
            raise Rejected("Límite horario de acciones o alertas")
        if events and now - events[0][0] < self.policy.intervalo_min_s:
            raise Rejected("Intervalo mínimo entre acciones")

    def distance_available(self):
        sample = self.node("uno")["muestra"]
        return sample is not None and sample["lecturas"]["distancia_cm"] is not None

    def begin_delivery(self, command, session, age):
        active = self.arbiter.active() if self.arbiter else None
        reserved = self.store.event_by_id("reserva", command.id)
        remaining = epoch(command.expira) - self.wall()
        if reserved != command.model_dump() or self.store.event_by_id("resultado", command.id):
            return None, 0
        sample = self.local_sample
        manual = self.store.state("manual_hasta")
        if (not active or (active.role, active.term) != (command.maquina, command.mandato) or
                remaining <= 0.2 or age >= 1 or not sample or sample.sesion != session or
                (command.origen == "agente" and (not self.distance_available() or
                                               (manual and epoch(manual) > self.wall())))):
            self.serial_ack(session, command.id, False)
            return None, 0
        ticket = self.store.event("serie", command.id, self.wall(), reserved)
        return ticket, remaining

    def manual(self, request):
        if not self.arbiter:
            return self.request_pc("/interno/manual", request.model_dump())
        with self.actuation_lock:
            active = self.arbiter.active()
            if not active:
                raise Rejected("Sin mandato activo")
            previous = self.store.event_by_id("reserva", request.id)
            if previous:
                if (previous["origen"] != "manual" or previous["accion"] != request.accion or
                        previous["duracion_s"] != request.duracion_s):
                    raise Rejected("ID de orden usado con otro contenido")
                return {"id": request.id, "estado": "ya registrada"}
            command = Command(id=request.id, accion=request.accion, duracion_s=request.duracion_s,
                              origen="manual", motivo="Control manual confirmado", expira=stamp(self.wall() + 6),
                              maquina=active.role, mandato=active.term)
            self.reserve(command)
        if not self.publish(self.backend_mqtt, "actuador/led/cmd", command, expiry=6):
            raise Rejected("Orden registrada. Broker sin confirmación")
        return {"id": request.id, "estado": "publicada", "manual_hasta": self.store.state("manual_hasta")}

    def apply_proposal(self, proposal):
        with self.decision_lock:
            term = self.term()
            if not term:
                raise Rejected("Esta máquina no es líder")
            now = self.wall()
            old = self.store.event_by_id("decision", proposal.id)
            if old:
                return old
            if not 0.2 <= epoch(proposal.expira) - now <= 9 or not self.is_recent(proposal.creado, 8):
                raise Rejected("Propuesta vencida")
            if (proposal.accion not in self.policy.permitidas or proposal.duracion_s != self.policy.duracion_s or
                    proposal.umbral_cm != self.policy.umbral_cm):
                raise Rejected("Acción o duración fuera de política")
            prediction = self.prediction()
            if (not prediction or prediction["modelo"] != proposal.modelo or
                    prediction["fuente"] != proposal.fuente or not self.node("nano")["vigente"] or
                    proposal.previsto_cm >= self.policy.umbral_cm or
                    prediction["previsto_cm"] >= min(self.policy.umbral_cm, prediction["actual_cm"])):
                raise Rejected("Sin sensores y pronóstico congruentes y vigentes")
            if proposal.fuente != "real":
                raise Rejected("Los datos simulados no accionan el Nano")
            command = Command(id=proposal.id, accion=proposal.accion, duracion_s=proposal.duracion_s,
                              origen="agente", motivo=proposal.motivo, expira=proposal.expira,
                              maquina=self.settings.host, mandato=term)
            try:
                if self.arbiter:
                    self.reserve(command)
                else:
                    self.request_pc("/interno/autorizar", command.model_dump())
                if self.term() != term or not self.publish(self.agent_mqtt, "actuador/led/cmd", command, expiry=8):
                    raise Rejected("Orden reservada sin confirmación de publicación")
                decision = Decision(propuesta=proposal, estado="autorizada", motivo=proposal.motivo, ts=stamp(now))
            except Rejected as error:
                # El ciclo no registra una alerta por cada muestra durante el enfriamiento.
                if str(error) in {"Control manual prioritario", "Límite horario de acciones o alertas",
                                  "Intervalo mínimo entre acciones", "Orden repetida"}:
                    raise
                decision = Decision(propuesta=proposal, estado="rechazada", motivo=str(error), ts=stamp(now))
            if self.term() == term:
                self.store.event("decision", proposal.id, now, decision.model_dump())
                self.publish(self.agent_mqtt, "agente/decision", decision)
            return decision.model_dump()

    def submit_local_proposal(self, proposal):
        if self.term() or self.settings.host != "pc":
            return self.apply_proposal(proposal)
        active = self.arbiter.active()
        if not active or active.role != "pi":
            raise Rejected("Sin líder disponible")
        try:
            response = self.peer.post(self.settings.pi_url + "/interno/propuesta", json=proposal.model_dump(),
                                      headers={"Authorization": "Bearer " + self.settings.agent_token})
            if response.is_success:
                return response.json()
            raise Rejected(response.json().get("detail", "Propuesta rechazada por Raspberry"))
        except httpx.HTTPError as error:
            raise Rejected("Raspberry no disponible") from error

    def remember_isolated_proposal(self, proposal):
        with self.decision_lock:
            if not self.isolated_leader() or self.store.event_by_id("decision", proposal.id):
                return
            now = self.wall()
            self.check_frequency(now, "aviso-local")
            decision = Decision(propuesta=proposal, estado="rechazada", ts=stamp(now),
                                motivo="PC sin contacto. La orden al LED requiere un mandato")
            self.store.event("decision", proposal.id, now, decision.model_dump())
            self.store.event("aviso-local", proposal.id, now, {"id": proposal.id})

    def rules_loop(self):
        while not self.stop.wait(1):
            isolated = self.isolated_leader()
            if self.settings.simulate or not (self.term() or isolated):
                continue
            try:
                if self.arbiter:
                    self.check_frequency(self.wall())
                else:
                    # Evita insistir a cada muestra si el árbitro rechaza una acción.
                    pause = self.store.state("pausa-agente")
                    if pause and epoch(pause) > self.wall():
                        continue
                proposal = decide(self.settings.team, self.prediction(), self.policy, self.wall())
                if proposal and isolated:
                    self.remember_isolated_proposal(proposal)
                elif proposal:
                    self.apply_proposal(proposal)
            except Rejected:
                self.store.set_state("pausa-agente", stamp(self.wall() + 4))
