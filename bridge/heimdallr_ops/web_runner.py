"""Narrow privileged runner for the Ulfberht Heimdallr web action.

This module is installed root-owned and invoked without command-line arguments by
the Ragnar web process through one sudoers entry. It accepts a small JSON request
on stdin; it never accepts a shell command, path, or arbitrary playbook.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from . import engage, fresh, inventory_settings, recon, report, wireless
from .engagement import ActiveEngagement

CONFIG_FILE = Path("/etc/heimdallr-red/runner.json")
LOCK_FILE = "/run/lock/ulfberht-heimdallr-action.lock"
MAX_REQUEST_BYTES = 65536
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
BROADCAST_MAC = "ff:ff:ff:ff:ff:ff"
UPDATES_FILE = Path("/var/lib/heimdallr/updates.json")
UPDATE_STATUS_FILE = Path("/var/lib/heimdallr/update-status.json")
UPDATE_REQUEST_FILE = Path("/var/lib/heimdallr/update-request.json")
SENSOR_STATUS_FILE = Path("/var/lib/heimdallr/status.json")


def _unicast_mac(value: str) -> bool:
    try:
        first = int(value[:2], 16)
    except (TypeError, ValueError):
        return False
    return bool(MAC_RE.fullmatch(value) and value != "00:00:00:00:00:00" and not (first & 1))


def _reply(ok: bool, **values: Any) -> int:
    sys.stdout.write(json.dumps({"ok": ok, **values}, separators=(",", ":")) + "\n")
    return 0 if ok else 2


def _fire_captured(argv: list[str], events: list[str]) -> int:
    """Keep tool output out of the runner's JSON stdout response."""
    result = subprocess.run(argv, check=False, text=True, capture_output=True)
    output = (result.stdout or "") + (result.stderr or "")
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    for line in lines[-12:]:
        events.append(line[:400])
    return result.returncode


def _read_request() -> dict[str, Any]:
    raw = sys.stdin.buffer.readline(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        raise ValueError("request is too large")
    if not raw:
        raise ValueError("request JSON is required on stdin")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("request must be a JSON object")
    return value


def _config() -> dict[str, str]:
    try:
        value = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError("runner configuration is unavailable") from exc
    if not isinstance(value, dict):
        raise RuntimeError("runner configuration is invalid")
    return value


def _interfaces() -> list[dict[str, Any]]:
    rows = wireless.list_interfaces()
    return [row for row in rows if row.get("type") in ("managed", "monitor")]


def _json_file(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _fresh_status() -> int:
    return _reply(True, **fresh.status())


def _fresh_start(data: dict[str, Any]) -> int:
    return _reply(True, request_at=fresh.start(data))


def _firmware_preview() -> dict[str, Any]:
    updates = _json_file(UPDATES_FILE)
    sensor = _json_file(SENSOR_STATUS_FILE)
    run = _json_file(UPDATE_STATUS_FILE)
    latest = updates.get("latest") if isinstance(updates.get("latest"), dict) else {}
    installed = updates.get("installed") if isinstance(updates.get("installed"), dict) else {}
    ready = updates.get("fw_ready") if isinstance(updates.get("fw_ready"), dict) else {}
    version = latest.get("firmware")
    current = sensor.get("fw_version") or installed.get("firmware")
    if not isinstance(version, str) or not isinstance(current, str):
        raise ValueError("A successful update check with installed and latest firmware versions is required.")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or not re.fullmatch(r"\d+\.\d+\.\d+", current):
        raise ValueError("Firmware versions are not in the supported release format.")
    if updates.get("ok") is not True or not isinstance(updates.get("checked"), (int, float)) or time.time() - updates["checked"] > 86400:
        raise ValueError("Run Check for Updates first; the release check is missing, failed, or older than 24 hours.")
    current_tuple = tuple(int(part) for part in current.split("."))
    latest_tuple = tuple(int(part) for part in version.split("."))
    if latest_tuple <= current_tuple:
        raise ValueError("The installed firmware is already current or newer; downgrades are blocked.")
    if sensor.get("state") != "connected" or not sensor.get("device"):
        raise ValueError("The Heimdallr sensor is not connected to the bridge.")
    if ready.get("ok") is not True:
        problems = ready.get("problems") if isinstance(ready.get("problems"), list) else []
        raise ValueError("Firmware update is not ready: " + ("; ".join(str(item) for item in problems) or "readiness was not confirmed"))
    if not Path("/etc/systemd/system/heimdallr-update.path").is_file():
        raise ValueError("The Heimdallr firmware update service is not installed.")
    if UPDATE_REQUEST_FILE.exists() or run.get("state") == "running":
        raise ValueError("Another Heimdallr update is queued or running.")
    return {"current": current, "latest": version, "device": sensor.get("device"),
            "chip": sensor.get("chip"), "checked": updates.get("checked")}


def _firmware_status() -> int:
    return _reply(True, update=_json_file(UPDATE_STATUS_FILE), queued=UPDATE_REQUEST_FILE.exists())


def _firmware_start(data: dict[str, Any]) -> int:
    if set(data) != {"op", "confirmed", "expected_version"} or data.get("confirmed") is not True:
        raise ValueError("explicit firmware-update confirmation is required")
    preview = _firmware_preview()
    if data.get("expected_version") != preview["latest"]:
        raise ValueError("The available firmware changed; check again before continuing.")
    payload = {"at": round(time.time(), 3), "what": "firmware"}
    UPDATE_REQUEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".update-request-", dir=str(UPDATE_REQUEST_FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, UPDATE_REQUEST_FILE)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
    return _reply(True, request_at=payload["at"], latest=preview["latest"], device=preview["device"])


def _ragnar_update_preview() -> int:
    from . import ragnar_update
    preview = ragnar_update.preview()
    bridge_config = _json_file(Path("/etc/ragnar/heimdallr.json"))
    if (bridge_config.get("patch_channel") != "ulfberht-ragnar"
            or bridge_config.get("patch_catalog_file") != "/var/lib/heimdallr-red/ulfberht-ragnar-patch.json"):
        preview.setdefault("blockers", []).append(
            "The shared Heimdallr updater is not configured for the Ulfbehrt patch channel. Update Heimdallr software and rerun its installer.")
    path_unit = Path("/etc/systemd/system/heimdallr-update.path")
    try:
        active = subprocess.run(["systemctl", "is-active", "heimdallr-update.path"],
                                capture_output=True, text=True, timeout=5)
        if not path_unit.is_file() or active.returncode != 0 or (active.stdout or "").strip() != "active":
            preview.setdefault("blockers", []).append("The shared Heimdallr update service is not active.")
    except (OSError, subprocess.SubprocessError):
        preview.setdefault("blockers", []).append("Could not verify the shared Heimdallr update service.")
    preview["ok"] = preview.get("ok") is True and not preview.get("blockers")
    return _reply(True, preview=preview)


def _ragnar_update_status() -> int:
    update = _json_file(Path("/var/lib/heimdallr-red/ragnar-update-status.json"))
    if update.get("state") in {"queued", "running"}:
        unit = update.get("worker_unit")
        active = False
        if isinstance(unit, str):
            try:
                result = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
                active = (result.stdout or "").strip() in {"active", "activating", "reloading", "deactivating"}
            except (OSError, subprocess.SubprocessError):
                pass
        if not active and time.time() - float(update.get("request_at") or 0) >= 30:
            update = dict(update, state="failed", message="The Ragnar update worker stopped. Check the installed revision before retrying.")
    update = dict(update)
    steps = update.get("steps")
    if isinstance(steps, dict):
        update["steps"] = {name: ({**row, "message": row.get("message", row.get("msg", ""))}
                                  if isinstance(row, dict) else row)
                           for name, row in steps.items()}
    update["queued"] = UPDATE_REQUEST_FILE.exists()
    return _reply(True, update=update)


def _ragnar_update_start(data: dict[str, Any]) -> int:
    if set(data) != {"op", "confirmed", "expected_commit"} or data.get("confirmed") is not True:
        raise ValueError("explicit Ragnar update confirmation is required")
    expected = data.get("expected_commit")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("expected Ragnar commit is invalid")
    bridge_config = _json_file(Path("/etc/ragnar/heimdallr.json"))
    if (bridge_config.get("patch_channel") != "ulfberht-ragnar"
            or bridge_config.get("patch_catalog_file") != "/var/lib/heimdallr-red/ulfberht-ragnar-patch.json"):
        raise ValueError("The shared Heimdallr updater is not configured for the Ulfbehrt patch channel. Update Heimdallr software and rerun its installer first.")
    try:
        path_unit = subprocess.run(["systemctl", "is-active", "heimdallr-update.path"],
                                   capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Could not verify the shared Heimdallr update service: " + str(exc)) from exc
    if (not Path("/etc/systemd/system/heimdallr-update.path").is_file()
            or path_unit.returncode != 0 or (path_unit.stdout or "").strip() != "active"):
        raise ValueError("The shared Heimdallr update service is not active. Update Heimdallr software first.")
    from . import ragnar_update
    preview = ragnar_update.preview()
    if not preview.get("ok") or preview.get("latest") != expected:
        raise ValueError("Ragnar update preflight refused: " + "; ".join(preview.get("blockers", [])))
    status = _json_file(ragnar_update.STATUS_FILE)
    if status.get("state") in {"queued", "running"}:
        unit = status.get("worker_unit")
        if isinstance(unit, str):
            result = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
            if (result.stdout or "").strip() in {"active", "activating", "reloading", "deactivating"}:
                raise ValueError("A Ragnar update is already queued or running.")
        if time.time() - float(status.get("request_at") or 0) < 30:
            raise ValueError("A Ragnar update is already queued or running.")
    request_at = round(time.time(), 3)
    unit_name = f"ulfberht-ragnar-update-{int(request_at * 1000)}.service"
    ragnar_update._write_status({"what": "ragnar", "request_at": request_at, "expected_commit": expected,
                                 "state": "queued", "worker_unit": unit_name,
                                 "message": "Waiting for the Ulfbehrt Ragnar update worker.", "steps": {}})
    package_root = str(Path(__file__).resolve().parents[1])
    try:
        result = subprocess.run(["systemd-run", f"--unit={unit_name}", "--collect", "--quiet",
                                 "--property=Type=exec", f"--property=WorkingDirectory={package_root}",
                                 sys.executable, "-m", "heimdallr_ops.ragnar_update", "--run", expected, str(request_at)],
                                capture_output=True, text=True, timeout=20)
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout or "systemd-run failed").strip())
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        ragnar_update._write_status({"what": "ragnar", "request_at": request_at, "state": "failed",
                                     "message": "Could not start the Ulfbehrt Ragnar update worker: " + str(exc), "steps": {}})
        raise ValueError("Could not start the Ulfbehrt Ragnar update worker: " + str(exc)) from exc
    return _reply(True, request_at=request_at, expected_commit=expected)


def _software_update_preview() -> int:
    from . import software_update
    with software_update.release_snapshot() as (snapshot, revision):
        plan = software_update.preview(red_repo_override=snapshot)
        plan["release_revision"] = revision
    return _reply(True, preview=plan)


def _software_update_status() -> int:
    update = _json_file(Path("/var/lib/heimdallr-red/software-update-status.json"))
    if update.get("state") in {"queued", "running"}:
        unit = update.get("worker_unit")
        active = False
        if isinstance(unit, str) and unit:
            try:
                result = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
                active = (result.stdout or "").strip() in {"active", "activating", "reloading", "deactivating"}
            except (OSError, subprocess.SubprocessError):
                pass
        startup_grace = time.time() - float(update.get("request_at") or 0) < 30
        if not active and not startup_grace:
            update = dict(update)
            update.update(state="failed", message="The Ulfbehrt software-update worker stopped; inspect service status before retrying.")
    return _reply(True, update=update)


def _software_update_start(data: dict[str, Any]) -> int:
    if set(data) != {"op", "confirmed", "expected_bridge", "expected_patch"} or data.get("confirmed") is not True:
        raise ValueError("explicit Heimdallr software-update confirmation is required")
    expected_bridge, expected_patch = data.get("expected_bridge"), data.get("expected_patch")
    if (not isinstance(expected_bridge, str) or not re.fullmatch(r"\d+\.\d+\.\d+", expected_bridge)
            or not isinstance(expected_patch, str) or not re.fullmatch(r"\d+\.\d+\.\d+", expected_patch)):
        raise ValueError("reviewed software release versions are invalid")
    from . import software_update
    with software_update.release_snapshot() as (snapshot, _revision):
        preview = software_update.preview(red_repo_override=snapshot)
    if not preview.get("ok") or preview.get("bridge_latest") != expected_bridge or preview.get("patch_latest") != expected_patch:
        raise ValueError("Heimdallr software-update preflight refused: " + "; ".join(preview.get("blockers", [])))
    status_path = Path("/var/lib/heimdallr-red/software-update-status.json")
    status = _json_file(status_path)
    if status.get("state") in {"queued", "running"}:
        unit = status.get("worker_unit")
        if isinstance(unit, str) and unit:
            try:
                result = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=5)
                if (result.stdout or "").strip() in {"active", "activating", "reloading", "deactivating"}:
                    raise ValueError("A Heimdallr software update is already queued or running.")
            except (OSError, subprocess.SubprocessError):
                pass
    request_at = round(time.time(), 3)
    unit_name = f"ulfberht-software-update-{int(request_at * 1000)}.service"
    software_update._write({"what": "software", "request_at": request_at,
                            "expected_bridge": expected_bridge, "expected_patch": expected_patch,
                            "release_revision": _revision,
                            "state": "queued", "worker_unit": unit_name,
                            "message": "Waiting for the Ulfbehrt-aware software-update worker.", "steps": {}})
    package_root = str(Path(__file__).resolve().parents[1])
    try:
        started = subprocess.run(["systemd-run", f"--unit={unit_name}", "--collect", "--quiet",
                                  "--property=Type=exec", f"--property=WorkingDirectory={package_root}",
                                  sys.executable, "-m", "heimdallr_ops.software_update", "--run",
                                  expected_bridge, expected_patch, str(request_at)],
                                 capture_output=True, text=True, timeout=20)
        if started.returncode:
            detail = ((started.stdout or "") + (started.stderr or "")).strip()
            raise RuntimeError(detail or "systemd-run returned an error")
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        software_update._write({"what": "software", "request_at": request_at,
                                "expected_bridge": expected_bridge, "expected_patch": expected_patch,
                                "state": "failed", "worker_unit": unit_name,
                                "message": "Could not start the Heimdallr software-update worker: " + str(exc),
                                "steps": {}, "finished": round(time.time())})
        raise ValueError("Could not start the Heimdallr software-update worker: " + str(exc)) from exc
    return _reply(True, request_at=request_at)


def _oui_refresh(data: dict[str, Any]) -> int:
    if set(data) != {"op"}:
        raise ValueError("invalid IEEE manufacturer-list refresh request")
    update = _json_file(Path("/var/lib/heimdallr-red/software-update-status.json"))
    if update.get("state") in {"queued", "running"}:
        raise ValueError("wait for the Heimdallr software update to finish before refreshing the IEEE list")
    config = _config()
    ragnar_dir = config.get("ragnar_dir")
    if not isinstance(ragnar_dir, str) or not Path(ragnar_dir).is_absolute():
        raise RuntimeError("the configured Ragnar directory is invalid")
    target = Path(ragnar_dir) / "heimdallr_red_oui_snapshot.bin.gz"
    from . import oui_refresh
    result = oui_refresh.refresh(target)
    return _reply(True, refresh=result)


def _validated_target(data: dict[str, Any], config: dict[str, str]) -> tuple[ActiveEngagement, str | None, bool, dict[str, Any]]:
    bssid = str(data.get("bssid") or "").strip().lower()
    if not _unicast_mac(bssid) or bssid == BROADCAST_MAC:
        raise ValueError("select one observed AP BSSID")
    channel = data.get("channel")
    if isinstance(channel, bool) or not isinstance(channel, int):
        raise ValueError("channel must be an integer")
    ap = engage.resolve_bssid_target(bssid)
    if not ap or ap.get("channel") != channel:
        raise ValueError("selected BSSID/channel is not present in the current bridge inventory")

    broadcast_value = data.get("broadcast", False)
    if not isinstance(broadcast_value, bool):
        raise ValueError("broadcast must be an explicit boolean")
    broadcast = broadcast_value
    client_value = data.get("client")
    client = str(client_value or "").strip().lower() or None
    if broadcast and client:
        raise ValueError("choose one client or explicit broadcast scope")
    if not broadcast and (not client or not _unicast_mac(client) or client == BROADCAST_MAC or client == bssid):
        raise ValueError("select one observed client or explicitly choose broadcast")

    count = data.get("count", engage.DEFAULT_COUNT)
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= engage.MAX_COUNT:
        raise ValueError("count must be a finite integer from 1 to %d" % engage.MAX_COUNT)
    dwell = data.get("dwell_s", engage.DEFAULT_DWELL_S)
    if isinstance(dwell, bool) or not isinstance(dwell, (int, float)) or not 5 <= dwell <= 180:
        raise ValueError("dwell must be between 5 and 180 seconds")
    reconnect_scan = data.get("reconnect_scan", False)
    if not isinstance(reconnect_scan, bool):
        raise ValueError("reconnect_scan must be a boolean")

    interface = str(data.get("interface") or "").strip()
    available = {row["name"]: row for row in _interfaces()}
    selected_interface = available.get(interface)
    if not selected_interface:
        raise ValueError("select an available managed or monitor wireless interface")
    eid = str(data.get("engagement_id") or ("ui-" + uuid.uuid4().hex[:12]))
    engagement = ActiveEngagement.from_params(eid, bssid=bssid, channel=channel)
    validation_errors = engage.validate(
        engagement, client, mode="auto", count=count,
        iface=interface, broadcast=broadcast, reconnect_scan=reconnect_scan)
    if validation_errors:
        raise ValueError("; ".join(validation_errors))
    return engagement, client, broadcast, {
        "ap": ap,
        "interface": selected_interface,
        "count": count,
        "dwell_s": float(dwell),
        "reconnect_scan": reconnect_scan,
        "record_dir": config["record_dir"],
    }


def _preview(data: dict[str, Any]) -> int:
    if data.get("op") != "preview" or set(data) - {
        "op", "bssid", "channel", "client", "broadcast", "interface", "count", "dwell_s", "reconnect_scan"
    }:
        raise ValueError("invalid preview request fields")
    config = _config()
    engagement, client, broadcast, opts = _validated_target(data, config)
    if opts["reconnect_scan"] and not engage._bridge_supports_reconnect_scan():
        raise ValueError("channel sweep requires bridge 0.21.1 or newer")
    ap_age_seconds = None
    client_age_seconds = None
    client_observation_found = False
    try:
        inventory = recon.report_from_files(bssid=engagement.bssid)
        observed = (inventory.get("aps") or [None])[0]
        if isinstance(observed, dict):
            age = observed.get("age_seconds")
            if isinstance(age, int):
                ap_age_seconds = age
            if client:
                for row in observed.get("clients_last_observed") or []:
                    if row.get("mac") == client:
                        client_observation_found = True
                        age = row.get("age_seconds")
                        if isinstance(age, int):
                            client_age_seconds = age
                        break
    except (OSError, ValueError, TypeError):
        # The AP target validation still applies; freshness is advisory and should
        # never prevent an operator from reviewing a deliberately selected target.
        pass
    adapter = opts["interface"]["name"]
    ssid = engage.resolve_ssid(engagement.bssid)
    text = engage.confirmation_text(
        engagement, ssid, client, mode="auto", count=opts["count"],
        iface=opts["interface"]["name"], broadcast=broadcast,
        adapter=adapter, reconnect_scan=opts["reconnect_scan"])
    return _reply(True, engagement_id=engagement.engagement_id, confirmation=text,
                  ssid=ssid, bssid=engagement.bssid, channel=engagement.channel,
                  client=client, broadcast=broadcast, interface=opts["interface"],
                  count=opts["count"], dwell_s=opts["dwell_s"],
                  reconnect_scan=opts["reconnect_scan"],
                  ap_age_seconds=ap_age_seconds,
                  client_age_seconds=client_age_seconds,
                  client_observation_found=client_observation_found,
                  freshness_warning=(ap_age_seconds is None or ap_age_seconds > 300
                                     or (not broadcast and (
                                         not client_observation_found
                                         or client_age_seconds is None
                                         or client_age_seconds > 300))))


def _run(data: dict[str, Any]) -> int:
    allowed = {"op", "confirmed", "engagement_id", "bssid", "channel", "client",
               "broadcast", "interface", "count", "dwell_s", "reconnect_scan"}
    if data.get("op") != "run" or set(data) - allowed:
        raise ValueError("invalid run request fields")
    if data.get("confirmed") is not True:
        raise ValueError("explicit confirmation is required")
    config = _config()
    engagement, client, broadcast, opts = _validated_target(data, config)
    iface_info = opts["interface"]
    adapter = iface_info["name"]
    events: list[str] = []
    try:
        lock_fd = os.open(LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError as exc:
        raise RuntimeError("could not acquire the engagement lock") from exc
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("another scoped wireless action is already running") from exc
        result = engage.run_engagement(
            engagement, client=client, broadcast=broadcast, mode="auto",
            count=opts["count"], iface=iface_info["name"], adapter=adapter,
            reconnect_scan=opts["reconnect_scan"], dwell_s=opts["dwell_s"],
            assume_yes=False, confirm=lambda _prompt: True,
            aps_path=engage.APS_FILE, record_dir=opts["record_dir"],
            fire=lambda argv: _fire_captured(argv, events),
            out=lambda *parts: events.append(" ".join(str(part) for part in parts)))
    finally:
        os.close(lock_fd)

    if result.get("status") not in ("done", "fire-failed"):
        return _reply(False, error="engagement did not complete", status=result.get("status"),
                      events=events)
    published = None
    publish_warning = None
    try:
        snapshot = report.report_from_files(record_dir=opts["record_dir"])
        published = report.publish_snapshot(snapshot)
    except (OSError, ValueError) as exc:
        publish_warning = str(exc)
    # A failed injection is still a completed, recorded attempt. Return its report
    # so the UI can show the fire-error verdict and saved record.
    return _reply(True, status=result.get("status"),
                  engagement_id=engagement.engagement_id,
                  report=result.get("report"), record_path=result.get("record_path"),
                  target_intel_published=published, warning=publish_warning,
                  events=events)


def main() -> int:
    try:
        data = _read_request()
        operation = data.get("op")
        if operation == "interfaces":
            if set(data) != {"op"}:
                raise ValueError("invalid interface request fields")
            return _reply(True, interfaces=_interfaces())
        if operation == "fresh-status":
            if set(data) != {"op"}:
                raise ValueError("invalid Start Fresh status request")
            return _fresh_status()
        if operation == "fresh-start":
            return _fresh_start(data)
        if operation == "inventory-settings":
            if set(data) != {"op"}:
                raise ValueError("invalid inventory-settings request")
            return _reply(True, **inventory_settings.read())
        if operation == "inventory-settings-set":
            return _reply(True, enrich_unmanaged=inventory_settings.set_unmanaged(data))
        if operation == "firmware-preview":
            if set(data) != {"op"}:
                raise ValueError("invalid firmware preview request")
            return _reply(True, **_firmware_preview())
        if operation == "firmware-status":
            if set(data) != {"op"}:
                raise ValueError("invalid firmware status request")
            return _firmware_status()
        if operation == "firmware-start":
            return _firmware_start(data)
        if operation == "ragnar-update-preview":
            if set(data) != {"op"}:
                raise ValueError("invalid Ragnar update preview request")
            return _ragnar_update_preview()
        if operation == "ragnar-update-status":
            if set(data) != {"op"}:
                raise ValueError("invalid Ragnar update status request")
            return _ragnar_update_status()
        if operation == "ragnar-update-start":
            return _ragnar_update_start(data)
        if operation == "software-update-preview":
            if set(data) != {"op"}:
                raise ValueError("invalid software update preview request")
            return _software_update_preview()
        if operation == "software-update-status":
            if set(data) != {"op"}:
                raise ValueError("invalid software update status request")
            return _software_update_status()
        if operation == "software-update-start":
            return _software_update_start(data)
        if operation == "oui-refresh":
            return _oui_refresh(data)
        if operation == "preview":
            return _preview(data)
        if operation == "run":
            return _run(data)
        raise ValueError("unsupported operation")
    except (ValueError, OSError, RuntimeError, TypeError) as exc:
        return _reply(False, error=str(exc))
    except Exception:
        return _reply(False, error="scoped engagement runner failed unexpectedly")


if __name__ == "__main__":
    raise SystemExit(main())
