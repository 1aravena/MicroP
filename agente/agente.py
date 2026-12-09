"""Ejecuta el agente en el PC o en Actions con conexiones salientes."""
import argparse
import json
import os
from pathlib import Path
import time

from dotenv import load_dotenv
import httpx

from agente.reglas import Policy, decide
from agente.servicios import Drive, download, read_latest
from modelo.pronostico import forecast, verify


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("modo", choices=["local", "actions", "inicializar-drive"])
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--intervalo", type=float, default=0, help="Repetir localmente cada N segundos")
    args = parser.parse_args()
    load_dotenv()
    team = os.getenv("TEAM", "eqXX")
    if args.modo == "local":
        with httpx.Client(base_url=args.url, timeout=6, trust_env=False) as client:
            while True:
                try:
                    state = client.get("/api/estado").raise_for_status().json()
                    prediction = state["prediccion"]
                    decision = decide(team, prediction, Policy.model_validate(state["politica"]), time.time())
                    if decision:
                        token = os.environ["LOCAL_AGENT_TOKEN"]
                        response = client.post("/interno/propuesta", json=decision.model_dump(),
                                               headers={"Authorization": f"Bearer {token}"})
                        print(response.json(), flush=True)
                    else:
                        print("Sin propuesta vigente", flush=True)
                except httpx.HTTPError as error:
                    print(f"Backend no disponible ({type(error).__name__})", flush=True)
                    if args.intervalo <= 0:
                        raise SystemExit(1) from None
                if args.intervalo <= 0:
                    return
                time.sleep(max(1, args.intervalo))

    drive = Drive(os.environ["DRIVE_URL"], os.environ["DRIVE_KEY"])
    if args.modo == "inicializar-drive":
        folder = Path(__file__).parent / "Agente_eqXX"
        drive.request("init", archivos={name: (folder / name).read_text(encoding="utf-8")
                                        for name in ("agente.md", "politicas.json", "memoria.jsonl", "decision.json")})
        print(drive.request("ping"))
        return
    policy = Policy.model_validate(drive.request("read")["politica"])
    repo, token = os.environ["HF_DATASET"], os.environ["HF_TOKEN"]
    horizon = int(os.getenv("HORIZON_S", "20"))
    model = verify(json.loads(download(repo, "model.json", token).read_text(encoding="utf-8")), horizon, "real")
    prediction = forecast(read_latest(repo, token), model, time.time())
    decision = decide(team, prediction, policy, time.time())
    if decision:
        drive.request("decision", decision=decision.model_dump())
        print(f"Propuesta {decision.id} enviada a Drive")
    else:
        print("Sin propuesta. Se requiere una lectura real fresca y una proyección que cruce el umbral.")


if __name__ == "__main__":
    main()
