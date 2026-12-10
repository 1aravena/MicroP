"""Integración con dos procesos Mosquitto reales y sensores de prueba."""
from pathlib import Path
from secrets import token_urlsafe
import os
import shutil
import socket
import subprocess
from time import monotonic, sleep

import pytest

from backend.s3_config import Settings
from backend.s3_runtime import Runtime
from broker.generar import build
from puente.mqtt import Mqtt
from puente.serial_mqtt import Frame


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(condition, seconds=10):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        if condition():
            return
        sleep(.08)
    assert condition(), "El estado esperado no se alcanzó antes del vencimiento"


def test_real_brokers_acl_bridge_recovery(tmp_path, monkeypatch):
    binary = os.getenv("MOSQUITTO_BIN") or shutil.which("mosquitto")
    passwd = os.getenv("MOSQUITTO_PASSWD_BIN") or shutil.which("mosquitto_passwd")
    if not binary or not passwd:
        pytest.skip("Requiere los binarios de Mosquitto")
    pc_port, pi_port = free_port(), free_port()
    while pi_port == pc_port:
        pi_port = free_port()
    for name in ("NODE", "BACKEND", "AGENT", "BRIDGE"):
        monkeypatch.setenv(f"MQTT_{name}_PASSWORD", token_urlsafe(25))
    monkeypatch.setenv("PC_USB_IP", "127.0.0.1")
    monkeypatch.setenv("PC_MQTT_PORT", str(pc_port))
    binaries = Path(binary).resolve()
    for role, port in (("pc", pc_port), ("pi", pi_port)):
        monkeypatch.setenv("MICRO_HOST", role)
        monkeypatch.setenv("MQTT_PORT", str(port))
        build(Settings.environment(), tmp_path / role, passwd)
    processes = {}

    def launch(role):
        with (tmp_path / f"{role}.log").open("ab") as log:
            process = subprocess.Popen([str(binaries), "-v", "-c", "mosquitto.conf"],
                                       cwd=tmp_path / role, stdout=log, stderr=log)
        processes[role] = process
        sleep(.3)
        assert process.poll() is None, (tmp_path / f"{role}.log").read_text(errors="replace")

    def stop(role):
        process = processes[role]
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)

    pc = Runtime(Settings(host="pc", mqtt_port=pc_port, db=tmp_path / "pc.sqlite",
                          backend_password=os.environ["MQTT_BACKEND_PASSWORD"],
                          node_password=os.environ["MQTT_NODE_PASSWORD"],
                          agent_password=os.environ["MQTT_AGENT_PASSWORD"]))
    pi = Runtime(Settings(host="pi", mqtt_port=pi_port, db=tmp_path / "pi.sqlite",
                          backend_password=os.environ["MQTT_BACKEND_PASSWORD"],
                          node_password=os.environ["MQTT_NODE_PASSWORD"],
                          agent_password=os.environ["MQTT_AGENT_PASSWORD"]))

    def reading(seq):
        pi.serial_sample("prueba-uno", Frame(seq=seq, ms=seq * 200,
                                            lecturas={"distancia_cm": 50, "sonido_digital": False}))

    try:
        launch("pc")
        launch("pi")
        pc.start()
        pi.start()
        wait_for(pi.backend_mqtt.subscribed.is_set)
        wait_for(pc.node_mqtt.subscribed.is_set)
        # El usuario Uno solo escribe telemetría y estado, de modo que un comando
        # publicado con su identidad recibe un PUBACK de denegación.
        assert not pi.node_mqtt.publish(pi.topic("actuador/led/cmd"), '{"prueba":true}')
        reading(0)
        wait_for(lambda: len(pc.store.samples("uno")) == 1)
        stop("pi")
        wait_for(lambda: not pi.node_mqtt.connected.is_set())
        for seq in range(1, 9):
            reading(seq)
        assert pi.store.pending() is not None
        assert len(pc.store.samples("uno")) == 1
        launch("pi")
        wait_for(lambda: len(pc.store.samples("uno")) == 9, seconds=18)
        assert [row["seq"] for row in pc.store.samples("uno")] == list(range(9))
        wait_for(lambda: pi.store.pending() is None)
        stop("pc")
        wait_for(lambda: not pc.backend_mqtt.connected.is_set())
        reading(9)
        assert pi.store.samples("uno")[-1]["seq"] == 9
        assert pi.store.pending() is not None
        launch("pc")
        wait_for(lambda: pi.store.pending() is None, seconds=18)
        assert pc.store.samples("uno")[-1]["seq"] == 9
        pc.serial_sample("prueba-nano", Frame(seq=0, ms=0, lecturas={"pir": False, "radar": True},
                                              led=False, seguro=True))
        wait_for(lambda: pc.store.pending() is None)
        assert pi.store.samples("nano")[-1]["lecturas"] == {"pir": False, "radar": True}
    except AssertionError as error:
        logs = "\n".join(f"{role}:\n" + "\n".join((tmp_path / f"{role}.log").read_text(
            errors="replace").splitlines()[-35:]) for role in processes)
        raise AssertionError(f"{error}\n{logs}") from error
    finally:
        pc.close()
        pi.close()
        for role in processes:
            stop(role)
