from hashlib import sha256
from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from backend.s3_wire import Proposal, Wire, epoch, stamp


class Policy(Wire):
    model_config = ConfigDict(serialize_by_alias=True)
    schema_version: Literal[1] = Field(alias="schema")
    permitidas: list[Literal["encender"]] = Field(min_length=1, max_length=1)
    umbral_cm: Annotated[float, Field(ge=2, le=400)]
    duracion_s: Annotated[int, Field(ge=1, le=30)]
    intervalo_min_s: Annotated[int, Field(ge=10, le=3600)]
    max_acciones_hora: Annotated[int, Field(ge=1, le=30)]
    max_alertas_hora: Annotated[int, Field(ge=1, le=30)]


def decide(team, prediction, policy, now, llm=None):
    if not prediction or prediction["previsto_cm"] >= min(policy.umbral_cm, prediction["actual_cm"]):
        return None
    expiration = min(epoch(prediction["objetivo"]), now + 8)
    if expiration <= now + 0.5:
        return None
    fingerprint = f'{team}:{prediction["observado"]}:{prediction["modelo"]}'
    key = sha256(fingerprint.encode()).hexdigest()[:24]
    reason = (f'La distancia proyectada es {prediction["previsto_cm"]:.1f} cm '
              f'en {prediction["horizonte_s"]} s, bajo el umbral de {policy.umbral_cm:.1f} cm.')
    if llm:
        # El adaptador opcional solo se consulta para el informe. Sus fallas
        # nunca alteran el motivo verificable ni la decisión física.
        try:
            llm(reason)
        except Exception:
            pass
    return Proposal(id=key, accion="encender", duracion_s=policy.duracion_s, motivo=reason,
                    creado=stamp(now), expira=stamp(expiration), objetivo=prediction["objetivo"],
                    previsto_cm=prediction["previsto_cm"], umbral_cm=policy.umbral_cm,
                    modelo=prediction["modelo"], fuente=prediction["fuente"])
