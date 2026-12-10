"""Compuerta de publicación para ejecución local o en GitHub Actions."""
import argparse
import json
from pathlib import Path, PurePosixPath
import os

from dotenv import load_dotenv
from huggingface_hub import CommitOperationAdd

from agente.servicios import api, atomic_json, read_dataset
from modelo.pronostico import canonical, fit, verify


def main():
    parser = argparse.ArgumentParser()
    input_source = parser.add_mutually_exclusive_group()
    input_source.add_argument("--input", type=Path, help="Lecturas locales JSONL para pruebas")
    input_source.add_argument("--captura", default="", help="Archivo de lecturas de una toma real en Hugging Face")
    parser.add_argument("--simulado", action="store_true")
    parser.add_argument("--filtrar-ecos", action="store_true", help="Ajusta el pronóstico a los ecos de fondo del Uno")
    parser.add_argument("--publicar", action="store_true")
    parser.add_argument("--salida", type=Path, default=Path("data/entrenamiento"))
    args = parser.parse_args()
    if args.publicar and (args.simulado or args.input):
        parser.error("La publicación requiere lecturas reales del repositorio Hugging Face")
    if args.captura:
        capture = PurePosixPath(args.captura)
        if (args.simulado or not args.captura.startswith("lecturas/") or capture.suffix != ".jsonl"
                or ".." in capture.parts or "\\" in args.captura):
            parser.error("La captura debe ser un archivo real lecturas/*.jsonl en Hugging Face")
    load_dotenv()
    repo, token = os.getenv("HF_DATASET", ""), os.getenv("HF_TOKEN", "")
    rows = ([json.loads(line) for line in args.input.read_text(encoding="utf-8").splitlines() if line.strip()]
            if args.input else read_dataset(repo, token, paths=[args.captura] if args.captura else None))
    horizon = int(os.getenv("HORIZON_S", "20"))
    source = "simulada" if args.simulado else "real"
    artifact = fit(rows, horizon, source, filtrar_ecos=args.filtrar_ecos)
    body = artifact["modelo"]
    metrics = body["metricas"]
    passed = metrics["mae_modelo_cm"] < metrics["mae_persistencia_cm"]
    result = {"version": body["version"], "fuente": source, "horizonte_s": horizon,
              "aprobado": passed, **metrics}
    if args.captura:
        result["captura"] = args.captura
    if args.filtrar_ecos:
        result["filtrar_ecos"] = True
    print(json.dumps(result))
    atomic_json(args.salida / "metricas.json", result)
    if passed:
        verify(artifact, horizon, source)
        atomic_json(args.salida / "model.json", artifact)
    else:
        (args.salida / "model.json").unlink(missing_ok=True)
    if args.publicar:
        hf = api(token)
        head = hf.repo_info(repo, repo_type="dataset", timeout=5).sha
        version = body["version"]
        operations = [CommitOperationAdd(path_in_repo=f"evaluaciones/{version}.json",
                                         path_or_fileobj=canonical(result))]
        if passed:
            data = canonical(artifact)
            operations += [CommitOperationAdd(path_in_repo=path, path_or_fileobj=data)
                           for path in ("model.json", f"modelos/{version}.json")]
        hf.create_commit(repo_id=repo, repo_type="dataset", operations=operations, parent_commit=head,
                         commit_message=f"Validación temporal {version}, compuerta {'aprobada' if passed else 'cerrada'}")


if __name__ == "__main__":
    main()
