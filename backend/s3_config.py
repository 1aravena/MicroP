"""Configuración común del despliegue de la Solemne 3."""
import os
from dataclasses import dataclass
from pathlib import Path
import re


@dataclass(frozen=True)
class Settings:
    host: str = "pc"
    team: str = "eqXX"
    db: Path = Path("data/s3.sqlite")
    port: str = ""
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    pc_url: str = "http://192.168.137.1:8001"
    pi_url: str = "http://192.168.137.2:8001"
    cluster_key: str = ""
    manual_token: str = ""
    agent_token: str = ""
    node_password: str = ""
    backend_password: str = ""
    agent_password: str = ""
    prefer_pc: bool = False
    horizon: int = 20
    simulate: bool = False
    hf_repo: str = ""
    hf_token: str = ""
    drive_url: str = ""
    drive_key: str = ""

    @classmethod
    def environment(cls):
        return cls(
            host=os.getenv("MICRO_HOST", "pc"), team=os.getenv("TEAM", "eqXX"),
            db=Path(os.getenv("S3_DB", "data/s3.sqlite")), port=os.getenv("SERIAL_PORT", ""),
            mqtt_host=os.getenv("MQTT_HOST", "127.0.0.1"),
            mqtt_port=int(os.getenv("MQTT_PORT", "1883")),
            pc_url=os.getenv("PC_URL", "http://192.168.137.1:8001"),
            pi_url=os.getenv("PI_URL", "http://192.168.137.2:8001"),
            cluster_key=os.getenv("CLUSTER_KEY", ""), manual_token=os.getenv("MANUAL_TOKEN", ""),
            agent_token=os.getenv("LOCAL_AGENT_TOKEN", ""), node_password=os.getenv("MQTT_NODE_PASSWORD", ""),
            backend_password=os.getenv("MQTT_BACKEND_PASSWORD", ""),
            agent_password=os.getenv("MQTT_AGENT_PASSWORD", ""),
            prefer_pc=os.getenv("PREFER_PC", "0") == "1", horizon=int(os.getenv("HORIZON_S", "20")),
            simulate=os.getenv("ALLOW_SIMULATED", "0") == "1",
            hf_repo=os.getenv("HF_DATASET", ""), hf_token=os.getenv("HF_TOKEN", ""),
            drive_url=os.getenv("DRIVE_URL", ""), drive_key=os.getenv("DRIVE_KEY", ""),
        )

    def __post_init__(self):
        if self.host not in {"pc", "pi"} or not re.fullmatch(r"eq[A-Za-z0-9]{1,12}", self.team):
            raise ValueError("MICRO_HOST debe ser pc o pi y TEAM debe comenzar por eq")
        if not 3 <= self.horizon <= 120:
            raise ValueError("HORIZON_S debe estar entre 3 y 120")

    @property
    def node(self):
        return "nano" if self.host == "pc" else "uno"

    @property
    def root(self):
        return f"micro/{self.team}"
