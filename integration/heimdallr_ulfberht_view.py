"""Read-only Heimdallr status and passive inventory for Ulfberht's Mesh tab."""

import json
import os
import re
import subprocess
import time

import heimdallr_oui_registry

STATUS_PATH = "/var/lib/heimdallr/status.json"
APS_PATH = "/var/lib/heimdallr/aps.json"
CLIENTS_PATH = "/var/lib/heimdallr/clients.json"
TIMELINE_PATH = "/var/lib/heimdallr/timeline.json"
TARGET_INTEL_PATH = "/var/lib/heimdallr-red/target-intel.json"
STALE_AFTER_S = 90
PATCH_CONFIG_PATH = "/etc/heimdallr-red/runner.json"
PATCH_CATALOG_PATH = "/var/lib/heimdallr-red/ulfberht-ragnar-patch.json"
MAC_RE = re.compile(r"^[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.load(fh)
        return value
    except (OSError, ValueError):
        return None



def _installed_patch_version():
    """Identify the applied Heimdallr patch by its reverse-check against Ragnar."""
    config = _read_json(PATCH_CONFIG_PATH)
    ragnar_dir = config.get("ragnar_dir") if isinstance(config, dict) else None
    catalog = _read_json(PATCH_CATALOG_PATH)
    if not isinstance(ragnar_dir, str) or not isinstance(catalog, dict):
        return "unknown"
    try:
        head = subprocess.run(
            ["git", "-C", ragnar_dir, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if head.returncode:
        return "unknown"
    catalog_root = os.path.realpath(os.path.dirname(PATCH_CATALOG_PATH))
    releases = catalog.get("releases")
    if not isinstance(releases, list):
        return "unknown"
    for release in reversed(releases):
        if not isinstance(release, dict):
            continue
        rel = release.get("patch")
        if not isinstance(rel, str) or os.path.isabs(rel) or ".." in rel.split("/"):
            continue
        patch_path = os.path.realpath(os.path.join(catalog_root, rel))
        if os.path.commonpath([catalog_root, patch_path]) != catalog_root or not os.path.isfile(patch_path):
            continue
        try:
            check = subprocess.run(
                ["git", "-C", ragnar_dir, "apply", "--reverse", "--check", patch_path],
                capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        if check.returncode == 0:
            return str(release.get("version") or "unknown")
    return "unknown"


def _rows(value, key_name):
    """Convert bridge keyed snapshots or wrapped/list snapshots into rows."""
    if isinstance(value, dict):
        inner = value.get(key_name)
        if isinstance(inner, (dict, list)):
            value = inner
        if isinstance(value, dict):
            return [(key, row) for key, row in value.items() if isinstance(row, dict)]
        if isinstance(value, list):
            return [(None, row) for row in value if isinstance(row, dict)]
    if isinstance(value, list):
        return [(None, row) for row in value if isinstance(row, dict)]
    return []


def _pmf_label(value):
    if value == 0:
        return "off"
    if value == 1:
        return "optional"
    if value == 2:
        return "required"
    return "unknown"



def _oui_vendor_map(bssids):
    return heimdallr_oui_registry.vendor_map(bssids)


def _with_oui(row, vendors):
    result = dict(row)
    result.update(vendors.get(str(row.get("bssid") or "").lower(),
                              {"manufacturer": None, "manufacturer_status": "unknown"}))
    return result


def _oui_database_info():
    return heimdallr_oui_registry.metadata()


def _transition_watch(now):
    if not os.path.isfile(TIMELINE_PATH):
        return {"available": False, "reason": "Timeline history is not available on the Bridge.", "transitions": []}
    data = _read_json(TIMELINE_PATH)
    if not isinstance(data, dict):
        return {"available": False, "reason": "Timeline history could not be read.", "transitions": []}
    cutoff = now - 7 * 86400
    rows = []
    for mac, device in data.items():
        if not MAC_RE.fullmatch(str(mac)) or not isinstance(device, dict):
            continue
        name = str(device.get("name") or "").strip()
        events = device.get("events")
        if not isinstance(events, list):
            continue
        for event in events:
            if not isinstance(event, dict) or event.get("kind") not in {"join", "roam", "kicked", "left"}:
                continue
            ts = event.get("ts")
            bssid = str(event.get("bssid") or "").lower()
            if not isinstance(ts, (int, float)) or ts < cutoff or not MAC_RE.fullmatch(bssid):
                continue
            source = str(event.get("from") or "").lower()
            rows.append({
                "client": str(mac).lower(), "client_name": name or None,
                "kind": event["kind"], "ts": ts, "bssid": bssid,
                "from_bssid": source if MAC_RE.fullmatch(source) else None,
                "ssid": str(event.get("ssid") or ""), "channel": event.get("ch"),
                "rssi": event.get("rssi"), "why": str(event.get("why") or ""),
                "count": event.get("count", 1),
            })
    rows.sort(key=lambda item: (item["ts"], item["client"]), reverse=True)
    return {"available": True, "window_days": 7, "event_count": len(rows), "transitions": rows[:500]}


def snapshot(now=None):
    stamp = time.time() if now is None else float(now)
    status = _read_json(STATUS_PATH)
    status = status if isinstance(status, dict) else {}
    heartbeat = status.get("heartbeat")
    heartbeat = heartbeat if isinstance(heartbeat, dict) else {}
    last_heard = status.get("last_heard")
    age = max(0, int(stamp - last_heard)) if isinstance(last_heard, (int, float)) else None
    state = status.get("state") or "unknown"
    connected = state == "connected" and (age is None or age <= STALE_AFTER_S)

    aps = []
    for key, raw in _rows(_read_json(APS_PATH), "aps"):
        bssid = str(raw.get("bssid") or key or "").lower()
        if not MAC_RE.match(bssid):
            continue
        ssid = str(raw.get("ssid") or "").strip()
        ssid_known = bool(ssid) and ssid.lower() not in {"(hidden or unknown)", "hidden", "unknown"}
        last_seen = raw.get("last_seen")
        aps.append({
            "bssid": bssid,
            "ssid": ssid if ssid_known else "(hidden or unknown)",
            "ssid_known": ssid_known,
            "channel": raw.get("ch"),
            "security": raw.get("sec") or "unknown",
            "pmf": raw.get("pmf"),
            "pmf_label": _pmf_label(raw.get("pmf")),
            "rssi": raw.get("rssi"),
            "last_seen": last_seen,
            "age_seconds": max(0, int(stamp - last_seen))
            if isinstance(last_seen, (int, float)) else None,
        })
    aps.sort(key=lambda row: row.get("last_seen") or 0, reverse=True)
    oui = _oui_vendor_map(row["bssid"] for row in aps)
    aps = [_with_oui(row, oui) for row in aps]

    clients = []
    for key, raw in _rows(_read_json(CLIENTS_PATH), "clients"):
        mac = str(raw.get("mac") or key or "").lower()
        if not MAC_RE.match(mac):
            continue
        last_seen = raw.get("last_seen")
        clients.append({
            "mac": mac,
            "ssid": raw.get("ssid") or "",
            "bssid": str(raw.get("bssid") or "").lower(),
            "channel": raw.get("ch"),
            "security": raw.get("sec") or "unknown",
            "pmf": raw.get("pmf"),
            "pmf_label": _pmf_label(raw.get("pmf")),
            "rssi": raw.get("rssi"),
            "joins": raw.get("joins") or 0,
            "roams": raw.get("roams") or 0,
            "last_seen": last_seen,
            "age_seconds": max(0, int(stamp - last_seen))
            if isinstance(last_seen, (int, float)) else None,
        })
    clients.sort(key=lambda row: row.get("last_seen") or 0, reverse=True)

    patch_version = _installed_patch_version()
    return {
        "installed": os.path.exists(STATUS_PATH),
        "manufacturer_database": _oui_database_info(),
        "sensor": {
            "state": state,
            "connected": connected,
            "stale": state == "connected" and not connected,
            "age_seconds": age,
            "node": status.get("node") or "",
            "bridge_version": status.get("bridge_version") or "unknown",
            "firmware_version": status.get("fw_version") or "unknown",
            "patch_version": patch_version,
            "chip": status.get("chip") or "unknown",
            "channel": heartbeat.get("ch"),
            "channel_count": heartbeat.get("n_channels"),
            "focus_channel": heartbeat.get("focus_ch") or 0,
            "aps_known": status.get("aps_known") or heartbeat.get("aps") or len(aps),
            "clients_known": status.get("clients_known") or len(clients),
            "management_frames": heartbeat.get("mgmt") or 0,
            "deauth_frames": heartbeat.get("frames") or 0,
            "dropped_frames": heartbeat.get("dropped") or 0,
        },
        "aps": aps[:300],
        "clients": clients[:1000],
        "generated_at": int(stamp),
    }


def target_intel_snapshot():
    """Read Ulfbehrt's published report without duplicating its aggregation logic."""
    watch = _transition_watch(time.time())
    report = _read_json(TARGET_INTEL_PATH)
    if not isinstance(report, dict) or report.get("schema_version") != 1:
        return {"available": False, "targets": [], "generated_at": None, "transition_watch": watch}
    targets = report.get("targets")
    if not isinstance(targets, list):
        return {"available": False, "targets": [], "generated_at": None, "transition_watch": watch}
    oui_bssids = [row.get("bssid") for row in targets if isinstance(row, dict)]
    for row in targets:
        if isinstance(row, dict):
            siblings = row.get("same_ssid_radios_observed")
            if isinstance(siblings, list):
                oui_bssids.extend(item.get("bssid") for item in siblings if isinstance(item, dict))
    oui = _oui_vendor_map(oui_bssids)
    targets = [
        {**_with_oui(row, oui),
         "same_ssid_radios_observed": [_with_oui(item, oui) for item in (row.get("same_ssid_radios_observed") or []) if isinstance(item, dict)]}
        if isinstance(row, dict) else row
        for row in targets
    ]
    return {
        "available": True,
        "manufacturer_database": _oui_database_info(),
        "generated_at": report.get("generated_at"),
        "target_count": report.get("target_count", len(targets)),
        "engagement_records": report.get("engagement_records", 0),
        "invalid_records": report.get("invalid_records", 0),
        "transition_watch": watch,
        "targets": targets,
    }
