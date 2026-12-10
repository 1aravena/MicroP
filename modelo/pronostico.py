"""Entrenamiento temporal y formato JSON para inferencia sin dependencias nativas."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from hashlib import sha256
from math import isfinite
from statistics import fmean
import json
import time

from pydantic import ValidationError

from backend.s3_wire import Sample, epoch, stamp

MIN_TRAIN = 20
MIN_TEST = 10
LOOKBACK_S = 2
ECHO_HISTORY_S = 4
TOLERANCE_S = 0.75


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def points(rows, source):
    streams = defaultdict(dict)
    for row in rows:
        try:
            sample = Sample.model_validate(row)
        except (ValidationError, ValueError):
            continue
        if sample.nodo == "uno" and sample.fuente == source:
            streams[sample.sesion][sample.seq] = (epoch(sample.ts), sample.lecturas.distancia_cm)
    return [sorted(stream.values(), key=lambda point: point[0]) for stream in streams.values() if stream]


def feature(series, times, index):
    ts, current = series[index]
    previous = bisect_right(times, ts - LOOKBACK_S, hi=index) - 1
    if previous < 0 or current is None:
        return None
    before, old = series[previous]
    if old is None or ts - before > LOOKBACK_S + TOLERANCE_S:
        return None
    return (current - old) / (ts - before)


def echo_features(series, times, index, slope):
    ts, current = series[index]
    start = bisect_left(times, ts - ECHO_HISTORY_S, hi=index)
    recent = sorted(value for _, value in series[start:index + 1] if value is not None)
    if len(recent) < 5:
        return 0.0, 0.0
    lower_quartile = recent[len(recent) // 4]
    if current - lower_quartile > 15.0:
        return 0.0, lower_quartile - current
    if recent[-1] - recent[0] <= 8.0 and -3.0 <= slope < -0.3:
        return slope, 0.0
    return 0.0, 0.0


def examples(rows, horizon, source, *, filtrar_ecos=False):
    prepared = []
    for series in points(rows, source):
        times = [item[0] for item in series]
        for index, (ts, current) in enumerate(series):
            slope = feature(series, times, index)
            if slope is None:
                continue
            target = bisect_left(times, ts + horizon, lo=index + 1)
            if target >= len(times):
                continue
            observed, value = series[target]
            if value is not None and observed - (ts + horizon) <= TOLERANCE_S:
                if filtrar_ecos:
                    slope, echo = echo_features(series, times, index, slope)
                    prepared.append((ts, observed, current, slope, value, echo))
                else:
                    prepared.append((ts, observed, current, slope, value))
    return sorted(prepared)


def estimate(current, slope, factor, echo_adjustment=0.0):
    return min(400.0, max(2.0, current + slope * factor + echo_adjustment))


def fit(rows, horizon, source, now=None, *, filtrar_ecos=False):
    dataset = examples(rows, horizon, source, filtrar_ecos=filtrar_ecos)
    if not dataset:
        raise ValueError("Sin ejemplos completos para el horizonte")
    split = dataset[int(0.7 * len(dataset))][0]
    train = [x for x in dataset if x[1] < split]
    lookback = ECHO_HISTORY_S if filtrar_ecos else LOOKBACK_S
    test = [x for x in dataset if x[0] >= split + lookback + TOLERANCE_S]
    if len(train) < MIN_TRAIN or len(test) < MIN_TEST:
        raise ValueError(f"Datos insuficientes (entrenamiento={len(train)}, validación={len(test)})")
    numerator = sum(slope * (target - actual) for _, _, actual, slope, target, *_ in train)
    denominator = sum(row[3] ** 2 for row in train)
    factor = max(0.0, min(2.0 * horizon, numerator / denominator)) if denominator else 0.0
    weight = 0.0
    if filtrar_ecos:
        numerator = sum(echo * (target - actual) for _, _, actual, _, target, echo in train)
        denominator = sum(row[5] ** 2 for row in train)
        weight = max(0.0, min(1.0, numerator / denominator)) if denominator else 0.0
    model = fmean(abs(target - estimate(actual, slope, factor, echo[0] * weight if echo else 0.0))
                  for _, _, actual, slope, target, *echo in test)
    baseline = fmean(abs(target - actual) for _, _, actual, _, target, *_ in test)
    body = {
        "schema": 2 if filtrar_ecos else 1, "version": int((time.time() if now is None else now) * 1000),
        "horizonte_s": horizon, "fuente": source, "factor": factor,
        "metricas": {"mae_modelo_cm": model, "mae_persistencia_cm": baseline,
                     "n_entrenamiento": len(train), "n_validacion": len(test), "corte": stamp(split)},
    }
    if filtrar_ecos:
        body["peso_eco"] = weight
    return {"modelo": body, "sha256": sha256(canonical(body)).hexdigest()}


def verify(artifact, horizon, source):
    if not isinstance(artifact, dict) or set(artifact) != {"modelo", "sha256"}:
        raise ValueError("Envoltorio de modelo inválido")
    body = artifact["modelo"]
    if not isinstance(body, dict):
        raise ValueError("Esquema de modelo inválido")
    schema = body.get("schema")
    if type(schema) is not int or schema not in (1, 2):
        raise ValueError("Esquema de modelo inválido")
    keys = {"schema", "version", "horizonte_s", "fuente", "factor", "metricas"}
    if schema == 2:
        keys.add("peso_eco")
    if set(body) != keys or type(body["version"]) is not int:
        raise ValueError("Versión de modelo inválida")
    if body["version"] <= 0 or type(body["horizonte_s"]) is not int or body["horizonte_s"] != horizon:
        raise ValueError("Horizonte o versión inválido")
    if body["fuente"] != source or sha256(canonical(body)).hexdigest() != artifact["sha256"]:
        raise ValueError("Procedencia o hash de modelo inválido")
    factor = body["factor"]
    if type(factor) not in {float, int} or not isfinite(factor) or not 0 <= factor <= 2 * horizon:
        raise ValueError("Factor inválido")
    if schema == 2:
        weight = body["peso_eco"]
        if type(weight) not in {float, int} or not isfinite(weight) or not 0 <= weight <= 1:
            raise ValueError("Peso de corrección de eco inválido")
    metrics = body["metricas"]
    keys = {"mae_modelo_cm", "mae_persistencia_cm", "n_entrenamiento", "n_validacion", "corte"}
    if not isinstance(metrics, dict) or set(metrics) != keys:
        raise ValueError("Métricas ausentes")
    errors = [metrics["mae_modelo_cm"], metrics["mae_persistencia_cm"]]
    if any(type(n) not in {float, int} or not isfinite(n) for n in errors) or not 0 <= errors[0] < errors[1] <= 398:
        raise ValueError("El modelo no supera a persistencia")
    if (type(metrics["n_entrenamiento"]) is not int or metrics["n_entrenamiento"] < MIN_TRAIN or
            type(metrics["n_validacion"]) is not int or metrics["n_validacion"] < MIN_TEST):
        raise ValueError("Métricas con muestra insuficiente")
    epoch(metrics["corte"])
    return body


def forecast(rows, model, now, freshness=8):
    streams = points(rows, model["fuente"])
    if not streams:
        return None
    series = max(streams, key=lambda entry: entry[-1][0])
    at, value = series[-1]
    if not -2 <= now - at <= freshness:
        return None
    times = [row[0] for row in series]
    index = len(series) - 1
    slope = feature(series, times, index)
    if slope is None:
        return None
    correction = 0.0
    if model["schema"] == 2:
        slope, echo = echo_features(series, times, index, slope)
        correction = echo * model["peso_eco"]
    return {"previsto_cm": round(estimate(value, slope, model["factor"], correction), 2), "actual_cm": value,
            "observado": stamp(at), "objetivo": stamp(at + model["horizonte_s"]),
            "horizonte_s": model["horizonte_s"], "modelo": f'v{model["version"]}', "fuente": model["fuente"]}
