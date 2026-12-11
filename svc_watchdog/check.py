"""Checker central: UNA instancia en la máquina, vigila los heartbeats de
TODOS los servicios configurados en services.yaml. Pensado para correr cada
10-15 min vía systemd timer (ver systemd/watchdog.timer).

A diferencia de heartbeat.py (que se copia dentro de cada proyecto), este
archivo no se duplica — vive una sola vez aquí y lee los ficheros de estado
que cada servicio va escribiendo en ~/.local/state/svc-watchdog/.
"""
import json
import os
import time
from pathlib import Path

import httpx
import yaml

from .heartbeat import STATE_DIR


def load_config(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def check_one(name: str, cfg: dict, state_dir: Path) -> str | None:
    """Devuelve un mensaje de alerta si algo va mal, o None si todo bien."""
    path = state_dir / f"{name}.json"
    max_age_s = cfg.get("max_age_minutes", 60) * 60
    fail_threshold = cfg.get("fail_threshold", 3)

    if not path.exists():
        return f"⚠️ {name}: nunca ha mandado un heartbeat (¿está integrado de verdad?)"

    data = json.loads(path.read_text())
    age_s = time.time() - data["ts"]

    if age_s > max_age_s:
        mins = int(age_s / 60)
        return f"⚠️ {name}: sin heartbeat desde hace {mins} min (umbral {cfg.get('max_age_minutes', 60)} min)"

    if not data["ok"] and data["consecutive_fails"] >= fail_threshold:
        return (f"⚠️ {name}: {data['consecutive_fails']} fallos consecutivos. "
                f"Último detalle: {data.get('detail', '(sin detalle)')}")

    return None


def send_telegram(token: str, chat_id: str, text: str) -> None:
    httpx.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=10,
    )


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="services.yaml")
    args = parser.parse_args()

    config = load_config(Path(args.config))
    token = os.environ.get("WATCHDOG_TELEGRAM_TOKEN")
    chat_id = os.environ.get("WATCHDOG_TELEGRAM_CHAT_ID")

    alerts = []
    for name, cfg in config.get("services", {}).items():
        alert = check_one(name, cfg, STATE_DIR)
        if alert:
            alerts.append(alert)
            print(alert)

    if alerts and token and chat_id:
        send_telegram(token, chat_id, "🐕 svc-watchdog:\n\n" + "\n".join(alerts))
    elif alerts:
        print("(hay alertas pero WATCHDOG_TELEGRAM_TOKEN/CHAT_ID no están configurados)")


if __name__ == "__main__":
    main()
