"""Adquisición serie independiente del broker y entrega al Nano."""
import json
import logging
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

import serial
from pydantic import ValidationError

from backend.s3_wire import Counter, Nano, Uno, Wire

log = logging.getLogger(__name__)


class Frame(Wire):
    seq: Counter
    ms: Counter
    lecturas: Uno | Nano
    led: bool | None = None
    seguro: bool | None = None


class SerialBridge:
    def __init__(self, runtime):
        self.runtime = runtime
        self.stop = Event()
        self.orders = Queue(maxsize=64)
        self.worker = Thread(target=self.run, name="serie")
        self.pending = {}
        self.session = uuid4().hex

    def start(self):
        self.worker.start()

    def close(self):
        self.stop.set()
        if self.worker.ident is not None:
            self.worker.join()

    def run(self):
        settings = self.runtime.settings
        while not self.stop.is_set():
            if not settings.port:
                return
            try:
                with serial.Serial(settings.port, 115200, timeout=0.1, write_timeout=0.2) as device:
                    self.session = uuid4().hex
                    self.read(device)
            except (serial.SerialException, OSError):
                log.warning("Serie %s no disponible; reintento", settings.node)
            finally:
                self.runtime.serial_offline(self.session)
                for key in self.pending:
                    self.runtime.serial_ack(self.session, key, None)
                self.pending.clear()
            self.stop.wait(1)

    def read(self, device):
        line = bytearray()
        overflow = False
        last = None
        heart = 0
        while not self.stop.is_set():
            for byte in device.read(min(device.in_waiting or 1, 4096)):
                if byte == 10:
                    if line and not overflow:
                        last = self.frame(line, last)
                    line.clear()
                    overflow = False
                elif len(line) < 384:
                    line.append(byte)
                else:
                    overflow = True
            if last and self.runtime.settings.node == "nano":
                now = monotonic()
                age = now - last[2]
                if age < 1 and now >= heart:
                    if self.runtime.nano_keepalive():
                        deadline = (last[1] + int(age * 1000) + 3500) & 0xffffffff
                        device.write(f"H {deadline}\n".encode("ascii"))
                    heart = now + 3
                self.deliver(device, last, age)

    def frame(self, line, last):
        try:
            payload = json.loads(line)
            if isinstance(payload, dict) and set(payload) == {"orden", "ok"}:
                key = payload["orden"]
                if isinstance(key, str) and type(payload["ok"]) is bool and key in self.pending:
                    self.pending.pop(key)
                    self.runtime.serial_ack(self.session, key, payload["ok"])
                return last
            frame = Frame.model_validate(payload)
            nano = self.runtime.settings.node == "nano"
            if nano != isinstance(frame.lecturas, Nano) or (nano and (frame.led is None or frame.seguro is None)):
                return last
        except (UnicodeError, ValueError, ValidationError):
            return last
        if last and (frame.seq < last[0] or (frame.seq <= 1 and frame.ms < last[1])):
            self.runtime.serial_offline(self.session)
            self.session = uuid4().hex
            self.pending.clear()
        self.runtime.serial_sample(self.session, frame)
        return frame.seq, frame.ms, monotonic()

    def deliver(self, device, last, age):
        now = monotonic()
        for key, expires in tuple(self.pending.items()):
            if expires <= now:
                self.pending.pop(key)
                self.runtime.serial_ack(self.session, key, None)
        try:
            command = self.orders.get_nowait()
        except Empty:
            return
        with self.runtime.actuation_lock:
            ticket, remaining = self.runtime.begin_delivery(command, self.session, age)
            if ticket is None:
                return
            # La lectura de millis() se tomó antes de llegar aquí, por lo que el
            # margen incorpora el tiempo de recepción USB y de escritura serie.
            deadline = (last[1] + int((age + remaining) * 1000) - 100) & 0xffffffff
            self.pending[command.id] = now + 2
            device.write(f"C {command.id} {ticket} {deadline} {command.duracion_s * 1000} "
                         f"{int(command.accion == 'encender')}\n".encode("ascii"))
