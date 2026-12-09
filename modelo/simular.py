"""Serie triangular determinista para probar la compuerta sin una maqueta."""
import argparse
from pathlib import Path

from backend.s3_store import dump
from backend.s3_wire import stamp


def rows(seconds=320, start=1780000000):
    for seq in range(seconds * 5):
        offset = seq / 5
        phase = offset % 100
        cm = 340 - min(phase, 100 - phase) * 6.5
        yield {"nodo": "uno", "sesion": "fixture-s3", "seq": seq, "ts": stamp(start + offset),
               "lecturas": {"distancia_cm": round(cm, 2), "sonido_digital": False}, "fuente": "simulada"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--salida", type=Path, default=Path("data/simuladas.jsonl"))
    args = parser.parse_args()
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text("\n".join(map(dump, rows())) + "\n", encoding="utf-8")
