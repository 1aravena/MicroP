"""Genera la configuración privada de Mosquitto a partir de .env."""
import argparse
from ipaddress import IPv4Address
import os
from pathlib import Path
import subprocess

from dotenv import load_dotenv

from backend.s3_config import Settings


def safe_value(key):
    value = os.environ.get(key, "")
    if not 20 <= len(value) <= 150 or not value.isascii() or any(
        not char.isalnum() and char not in "._~-" for char in value
    ):
        raise ValueError(f"{key}: usa 20–150 caracteres ASCII aptos para URL")
    return value


def build(settings, root, passwd_tool):
    source = Path(__file__).resolve().parent
    root.mkdir(parents=True, exist_ok=True)
    ip = str(IPv4Address(os.getenv("PC_USB_IP", "192.168.137.1")))
    hostname = settings.host
    bridge_password = safe_value("MQTT_BRIDGE_PASSWORD")
    users = {settings.node: safe_value("MQTT_NODE_PASSWORD"),
             "backend": safe_value("MQTT_BACKEND_PASSWORD"), "agente": safe_value("MQTT_AGENT_PASSWORD")}
    if hostname == "pc":
        users["bridge-pi"] = bridge_password
    conf = (source / "mosquitto.conf").read_text(encoding="utf-8").replace("@MQTT_PORT@", str(settings.mqtt_port))
    remote_port = int(os.getenv("PC_MQTT_PORT", "1883"))
    if hostname == "pc" and (ip != "127.0.0.1" or settings.mqtt_port != remote_port):
        conf += f"\nlistener {remote_port} {ip}\n"
    if hostname == "pi":
        conf += "\n" + (source / "bridge-pi.conf").read_text(encoding="utf-8")
    for key, value in {"ROOT": settings.root, "TEAM": settings.team, "PC_USB_IP": ip,
                       "PC_MQTT_PORT": str(remote_port), "BRIDGE_PASSWORD": bridge_password}.items():
        conf = conf.replace(f"@{key}@", value)
    acl = (source / "acl").read_text(encoding="utf-8").replace("@ROOT@", settings.root)
    password_file = root / "passwd.new"
    try:
        with os.fdopen(os.open(password_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                       "w", encoding="ascii", newline="\n") as stream:
            stream.writelines(f"{user}:{password}\n" for user, password in users.items())
        subprocess.run([passwd_tool, "-U", str(password_file.resolve())], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        password_file.replace(root / "passwd")
    finally:
        password_file.unlink(missing_ok=True)
    (root / "acl").write_text(acl, encoding="ascii")
    mosquitto = root / "mosquitto.conf"
    fd = os.open(mosquitto, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii", newline="\n") as output:
        output.write(conf)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--salida", type=Path, default=Path("broker/local"))
    parser.add_argument("--mosquitto-passwd", default="mosquitto_passwd")
    args = parser.parse_args()
    load_dotenv()
    build(Settings.environment(), args.salida, args.mosquitto_passwd)
    print(f"Archivos generados en {args.salida}")


if __name__ == "__main__":
    main()
