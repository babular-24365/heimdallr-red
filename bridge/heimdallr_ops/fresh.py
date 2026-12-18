"""Narrow interface to the Bridge's existing Start Fresh request."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

BRIDGE_CONFIG_FILE = Path("/etc/ragnar/heimdallr.json")
SENSOR_STATUS_FILE = Path("/var/lib/heimdallr/status.json")


def status() -> dict[str, Any]:
    try:
        sensor = json.loads(SENSOR_STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sensor = {}
    if not isinstance(sensor, dict):
        sensor = {}
    fresh = sensor.get("last_fresh") if isinstance(sensor.get("last_fresh"), dict) else {}
    return {"last_fresh": fresh, "sensor_connected": sensor.get("state") == "connected"}


def start(data: dict[str, Any]) -> float:
    if set(data) != {"op", "confirmed"} or data.get("confirmed") is not True:
        raise ValueError("explicit Start Fresh confirmation is required")
    try:
        config = json.loads(BRIDGE_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as exc:
        raise RuntimeError("Heimdallr Bridge configuration is unavailable or invalid") from exc
    if not isinstance(config, dict):
        raise RuntimeError("Heimdallr Bridge configuration is invalid")

    request_at = round(time.time(), 3)
    # Per-radio source mappings belong to the current site. Keep the local
    # export files and hand-authored device aliases, but unlink old-site scopes.
    config["client_inventory"] = {}
    config["fresh_request"] = {"at": request_at}
    old_stat = BRIDGE_CONFIG_FILE.stat() if BRIDGE_CONFIG_FILE.exists() else None
    BRIDGE_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".heimdallr-start-fresh-", dir=str(BRIDGE_CONFIG_FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(config, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_name, (old_stat.st_mode & 0o777) if old_stat else 0o644)
        if old_stat and hasattr(os, "chown"):
            os.chown(temp_name, old_stat.st_uid, old_stat.st_gid)
        os.replace(temp_name, BRIDGE_CONFIG_FILE)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
    return request_at
