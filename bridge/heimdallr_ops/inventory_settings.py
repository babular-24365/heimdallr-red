"""Persistent Red-only opt-in for enrichment on unmanaged radios."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

BRIDGE_CONFIG_FILE = Path("/etc/ragnar/heimdallr.json")


def read() -> dict[str, Any]:
    try:
        config = json.loads(BRIDGE_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as exc:
        raise RuntimeError("Heimdallr Bridge configuration is unavailable or invalid") from exc
    if not isinstance(config, dict):
        raise RuntimeError("Heimdallr Bridge configuration is invalid")
    settings = config.get("inventory_settings") or {}
    if not isinstance(settings, dict):
        raise RuntimeError("Heimdallr inventory settings are invalid")
    enabled = settings.get("enrich_unmanaged", False)
    if type(enabled) is not bool:
        raise RuntimeError("The unmanaged-network enrichment setting is invalid")
    return {"enrich_unmanaged": enabled}


def set_unmanaged(data: dict[str, Any]) -> bool:
    if set(data) != {"op", "enabled"} or type(data.get("enabled")) is not bool:
        raise ValueError("an explicit boolean enrichment setting is required")
    try:
        config = json.loads(BRIDGE_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError) as exc:
        raise RuntimeError("Heimdallr Bridge configuration is unavailable or invalid") from exc
    if not isinstance(config, dict):
        raise RuntimeError("Heimdallr Bridge configuration is invalid")
    settings = config.setdefault("inventory_settings", {})
    if not isinstance(settings, dict):
        raise RuntimeError("Heimdallr inventory settings are invalid")
    settings["enrich_unmanaged"] = data["enabled"]

    old_stat = BRIDGE_CONFIG_FILE.stat() if BRIDGE_CONFIG_FILE.exists() else None
    BRIDGE_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".heimdallr-inventory-settings-",
                                     dir=str(BRIDGE_CONFIG_FILE.parent))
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
    return data["enabled"]
