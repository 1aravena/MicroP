"""Contratos de telemetría, estado y órdenes de la Solemne 3."""
from datetime import datetime, timezone
from typing import Annotated, Literal
import math
import re

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

Node = Literal["uno", "nano"]
Role = Literal["pi", "pc"]
Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")]
Counter = Annotated[int, Field(ge=0, le=4294967295)]
FRESH_S = 8
OFFLINE_S = 12
UTC_FORMAT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def epoch(value):
    if not isinstance(value, str) or not UTC_FORMAT.fullmatch(value):
        raise ValueError("Se requiere hora UTC en formato ISO 8601 con Z")
    instant = datetime.fromisoformat(value[:-1] + "+00:00").timestamp()
    if not math.isfinite(instant):
        raise ValueError("Hora inválida")
    return instant


def checked_time(value):
    epoch(value)
    return value


Timestamp = Annotated[str, AfterValidator(checked_time)]


class Wire(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Uno(Wire):
    distancia_cm: Annotated[float, Field(ge=2, le=400)] | None
    sonido_digital: bool


class Nano(Wire):
    pir: bool
    radar: bool


class Sample(Wire):
    nodo: Node
    sesion: Id
    seq: Counter
    ts: Timestamp
    lecturas: Uno | Nano
    fuente: Literal["real", "simulada"]

    @model_validator(mode="after")
    def node_schema(self):
        if (self.nodo == "uno") != isinstance(self.lecturas, Uno):
            raise ValueError("Esquema de lecturas incompatible con el nodo")
        return self


class SampleAck(Wire):
    nodo: Node
    sesion: Id
    seq: Counter


class NodeStatus(Wire):
    nodo: Node
    sesion: Id
    en_linea: bool
    ts: Timestamp | None


class Heartbeat(Wire):
    maquina: Role
    mandato: Id
    ts: Timestamp


class Proposal(Wire):
    id: Id
    actuador: Literal["led"] = "led"
    accion: Literal["encender", "apagar"]
    duracion_s: Annotated[int, Field(ge=1, le=30)]
    motivo: Annotated[str, Field(min_length=1, max_length=320)]
    creado: Timestamp
    expira: Timestamp
    objetivo: Timestamp
    previsto_cm: Annotated[float, Field(ge=2, le=400)]
    umbral_cm: Annotated[float, Field(ge=2, le=400)]
    modelo: Id
    fuente: Literal["real", "simulada"]

    @model_validator(mode="after")
    def valid_window(self):
        if not 0 < epoch(self.expira) - epoch(self.creado) <= 120 or epoch(self.expira) > epoch(self.objetivo):
            raise ValueError("Ventana de decisión inválida")
        return self


class Command(Wire):
    id: Id
    actuador: Literal["led"] = "led"
    accion: Literal["encender", "apagar"]
    duracion_s: Annotated[int, Field(ge=1, le=30)]
    origen: Literal["manual", "agente"]
    motivo: Annotated[str, Field(min_length=1, max_length=320)]
    expira: Timestamp
    maquina: Role
    mandato: Id


class LedState(Wire):
    nodo: Literal["nano"] = "nano"
    sesion: Id
    encendido: bool
    seguro: bool
    ts: Timestamp
    orden: Id | None = None
    resultado: Literal["aplicada", "descartada", "sin_confirmar"] | None = None


class Decision(Wire):
    propuesta: Proposal
    estado: Literal["autorizada", "rechazada"]
    motivo: Annotated[str, Field(min_length=1, max_length=320)]
    ts: Timestamp


class Manual(Wire):
    id: Id
    accion: Literal["encender", "apagar"]
    duracion_s: Annotated[int, Field(ge=1, le=30)]
    confirmar: Literal[True]
