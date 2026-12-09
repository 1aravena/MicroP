"""Concesión de liderazgo arbitrada por el equipo que controla el LED."""
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from uuid import uuid4

LEASE_S = 15
BEAT_S = 5


@dataclass(frozen=True)
class Lease:
    role: str
    term: str
    until: float


class Arbiter:
    def __init__(self, prefer_pc=False, clock=monotonic):
        self.clock = clock
        self.lock = RLock()
        self.prefer_pc = prefer_pc
        self.startup_until = clock() + LEASE_S
        self.pc_quiet_until = self.startup_until
        self.current = None
        self.pi_requested = float("-inf")

    def active(self):
        with self.lock:
            current = self.current
            return current if current and current.until > self.clock() else None

    def grant(self, role):
        with self.lock:
            now = self.clock()
            if role == "pi" and not self.prefer_pc:
                self.pi_requested = now
            if now < self.startup_until:
                return None
            current = self.active()
            if current and current.role != role:
                return None
            prefer_pi = not self.prefer_pc and now - self.pi_requested < LEASE_S
            if role == "pc" and (prefer_pi or now < self.pc_quiet_until):
                return None
            if role == "pi" and self.prefer_pc:
                return None
            self.current = Lease(role, current.term if current else uuid4().hex, now + LEASE_S)
            return self.current

    def yield_pc(self, term):
        with self.lock:
            if self.clock() - self.pi_requested >= LEASE_S:
                return False
            current = self.active()
            if not current or current.role != "pc" or current.term != term:
                return False
            self.current = None
            # Deja que Pi renueve antes de volver a considerar candidato a PC.
            self.pc_quiet_until = self.clock() + BEAT_S
            return True
