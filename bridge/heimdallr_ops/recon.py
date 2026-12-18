"""Read-only inventory of APs and clients passively observed by Heimdallr.

This command reads the bridge's learned ``aps.json`` and ``clients.json`` files.
It does not start a scan, change bridge state, or initiate an engagement. Client
entries describe the last AP on which a client was observed; they do not prove
that the client is still associated or present.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Callable, Optional

APS_FILE = "/var/lib/heimdallr/aps.json"
CLIENTS_FILE = "/var/lib/heimdallr/clients.json"
TIMELINE_FILE = "/var/lib/heimdallr/timeline.json"
_MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def _read_json(path: str) -> object:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _mac(value: object) -> Optional[str]:
    if value is None:
        return None
    value = str(value).strip().lower()
    return value if _MAC_RE.fullmatch(value) else None


def _records(data: object, *, kind: str) -> dict[str, dict]:
    """Return a normalized MAC-keyed view of the bridge's persisted book format."""
    if not isinstance(data, dict):
        return {}
    result: dict[str, dict] = {}
    for key, value in data.items():
        if not isinstance(value, dict):
            continue
        mac = _mac(value.get("bssid") if kind == "ap" else key)
        if mac is None and kind == "ap":
            mac = _mac(key)
        if mac:
            result[mac] = value
    return result


def recon_report(aps_data: object, clients_data: object, *, bssid: Optional[str] = None,
                 now: Optional[float] = None) -> dict:
    """Build an inventory from the two passive bridge snapshots."""
    target = _mac(bssid) if bssid else None
    if bssid and target is None:
        raise ValueError("BSSID must be a MAC address")

    aps = _records(aps_data, kind="ap")
    clients = _records(clients_data, kind="client")
    stamp = time.time() if now is None else float(now)
    report_aps = []

    for ap_mac, ap in sorted(aps.items(), key=lambda row: (
            str(row[1].get("ssid") or "").casefold(), row[1].get("ch") or 0, row[0])):
        if target and ap_mac != target:
            continue
        last_seen = ap.get("last_seen")
        clients_here = []
        for client_mac, client in clients.items():
            if _mac(client.get("bssid")) != ap_mac:
                continue
            client_seen = client.get("last_seen")
            identity = client.get("identity")
            identity = identity if isinstance(identity, dict) else {}
            clients_here.append({
                "mac": client_mac,
                "display_name": identity.get("display_name"),
                "identity_source": identity.get("source"),
                "ssid": client.get("ssid"),
                "security": client.get("sec"),
                "pmf": client.get("pmf"),
                "rssi": client.get("rssi"),
                "channel": client.get("ch"),
                "last_seen": client_seen,
                "age_seconds": max(0, int(stamp - client_seen))
                if isinstance(client_seen, (int, float)) else None,
            })
        clients_here.sort(key=lambda item: (
            item["last_seen"] if isinstance(item["last_seen"], (int, float)) else 0,
            item["mac"]), reverse=True)
        report_aps.append({
            "bssid": ap_mac,
            "ssid": ap.get("ssid") or ("(hidden)" if ap.get("hidden") else "(unknown)"),
            "channel": ap.get("ch"),
            "security": ap.get("sec"),
            "pmf": ap.get("pmf"),
            "rssi": ap.get("rssi"),
            "first_seen": ap.get("first_seen"),
            "last_seen": last_seen,
            "age_seconds": max(0, int(stamp - last_seen))
            if isinstance(last_seen, (int, float)) else None,
            "clients_last_observed": clients_here,
        })

    return {
        "source": "Heimdallr passive observations",
        "generated_at": stamp,
        "ap_count": len(report_aps),
        "aps": report_aps,
    }


def report_from_files(*, aps_path: str = APS_FILE, clients_path: str = CLIENTS_FILE,
                      bssid: Optional[str] = None,
                      clock: Callable[[], float] = time.time) -> dict:
    """Read the bridge's AP/client snapshots and return a read-only recon report."""
    return recon_report(_read_json(aps_path), _read_json(clients_path), bssid=bssid, now=clock())


def render_text(report: dict) -> str:
    """Render the inventory while making its passive, historical nature explicit."""
    lines = ["Heimdallr passive Wi-Fi inventory",
             "Client entries are last-observed records, not confirmation of current association."]
    aps = report.get("aps") or []
    if not aps:
        lines.append("No matching AP observations found.")
        return "\n".join(lines)
    for ap in aps:
        age = ap.get("age_seconds")
        age_text = "%ss ago" % age if isinstance(age, int) else "time unknown"
        lines.extend([
            "",
            "%s — %s | channel %s | %s | PMF %s | RSSI %s | AP heard %s" % (
                ap.get("ssid"), ap.get("bssid"), ap.get("channel") or "?",
                ap.get("security") or "security unknown", ap.get("pmf", "unknown"),
                ap.get("rssi", "?"), age_text),
        ])
        clients = ap.get("clients_last_observed") or []
        if not clients:
            lines.append("  No client observations are recorded for this AP.")
            continue
        for client in clients:
            client_age = client.get("age_seconds")
            seen_text = "%ss ago" % client_age if isinstance(client_age, int) else "time unknown"
            name = client.get("display_name")
            label = "%s (%s)" % (name, client.get("mac")) if name else client.get("mac")
            lines.append("  client last observed: %s | %s | PMF %s | RSSI %s | %s" % (
                label, client.get("security") or "security unknown",
                client.get("pmf", "unknown"), client.get("rssi", "?"), seen_text))
    return "\n".join(lines)
