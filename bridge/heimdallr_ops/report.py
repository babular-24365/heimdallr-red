"""Combine observed AP radios with Red's saved engagement history."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from typing import Callable, Optional

from . import recon
from . import reader
from .engagement import ActiveEngagement

_MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
DEFAULT_SNAPSHOT_FILE = "/var/lib/heimdallr-red/target-intel.json"


def _mac(value: object) -> Optional[str]:
    if value is None:
        return None
    result = str(value).strip().lower()
    return result if _MAC_RE.fullmatch(result) else None


def _pmf(value: object) -> str:
    if isinstance(value, bool):
        return "required" if value else "off"
    if isinstance(value, int):
        return {0: "off", 1: "optional", 2: "required"}.get(value, str(value))
    return str(value or "unknown")


def _band(channel: object) -> str:
    if isinstance(channel, int):
        return "2.4 GHz" if channel <= 14 else "5 GHz"
    return "unknown"


def report_data(aps_data: object, records: list[dict], *, clients_data: object = None,
                timeline_data: object = None,
                bssid: Optional[str] = None,
                now: Optional[float] = None, invalid_records: int = 0) -> dict:
    """Aggregate AP observations and engagement records by exact BSSID."""
    stamp = time.time() if now is None else float(now)
    observed = recon.recon_report(aps_data, clients_data or {}, now=stamp).get("aps", [])
    timeline_devices = timeline_data if isinstance(timeline_data, dict) else {}
    target_filter = _mac(bssid) if bssid else None
    if bssid and target_filter is None:
        raise ValueError("BSSID must be a MAC address")

    ap_by_bssid = {ap["bssid"]: ap for ap in observed}
    histories: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        target = _mac(rec.get("target_bssid") or rec.get("bssid"))
        if not target:
            continue
        histories[target].append(rec)

    targets = set(ap_by_bssid) | set(histories)
    if target_filter:
        targets &= {target_filter}

    radio_history = {}
    for radio_bssid, rows in histories.items():
        radio_outcomes = Counter(str(row.get("verdict") or "unknown") for row in rows)
        radio_history[radio_bssid] = {
            "engagement_count": len(rows),
            "outcomes": dict(sorted(radio_outcomes.items())),
            "reaction_observed": True if radio_outcomes.get("landed", 0) else False,
        }

    radios_by_ssid: dict[str, list[dict]] = defaultdict(list)
    for ap in observed:
        ssid = ap.get("ssid")
        if isinstance(ssid, str) and ssid and ssid not in ("(hidden)", "(unknown)"):
            radio = {
                "bssid": ap["bssid"], "channel": ap.get("channel"),
                "band": _band(ap.get("channel")), "rssi": ap.get("rssi"),
                "security": ap.get("security"), "pmf": _pmf(ap.get("pmf")),
                "first_seen": ap.get("first_seen"),
                "last_seen": ap.get("last_seen"),
                "last_observed_age_seconds": ap.get("age_seconds"),
            }
            radio.update(radio_history.get(ap["bssid"], {
                "engagement_count": 0, "outcomes": {}, "reaction_observed": None,
            }))
            radios_by_ssid[ssid].append(radio)

    result = []
    for mac in sorted(targets):
        ap = ap_by_bssid.get(mac, {})
        ssid = ap.get("ssid") or next((r.get("target_ssid") for r in histories[mac]
                                       if r.get("target_ssid")), None)
        history = sorted(histories[mac], key=lambda r: (
            r.get("ts") if isinstance(r.get("ts"), (int, float)) else 0))
        outcomes = Counter(str(r.get("verdict") or "unknown") for r in history)
        clients_last_observed = ap.get("clients_last_observed", [])
        client_history: dict[str, list[dict]] = defaultdict(list)
        broadcast_history = []
        for run in history:
            client = _mac(run.get("client"))
            if run.get("broadcast"):
                broadcast_history.append(run)
            elif client:
                client_history[client].append(run)
        known_clients = {item.get("mac"): item for item in clients_last_observed}
        client_summaries = []
        for client_mac in sorted(set(known_clients) | set(client_history)):
            rows = client_history.get(client_mac, [])
            client_outcomes = Counter(str(row.get("verdict") or "unknown") for row in rows)
            seen = known_clients.get(client_mac, {})
            client_summaries.append({
                "mac": client_mac,
                "display_name": seen.get("display_name"),
                "identity_source": seen.get("identity_source"),
                "last_observed_age_seconds": seen.get("age_seconds"),
                "last_observed_rssi": seen.get("rssi"),
                "engagement_count": len(rows),
                "outcomes": dict(sorted(client_outcomes.items())),
                "harvests": sum(
                    int(row.get("harvests") or 0) for row in rows
                    if isinstance(row.get("harvests"), (int, float))),
                "engagements": [{
                    "id": row.get("engagement_id"), "ts": row.get("ts"),
                    "verdict": row.get("verdict"), "count": row.get("count"),
                    "true_count": row.get("true_count"), "harvests": row.get("harvests"),
                } for row in rows],
            })
        broadcast_outcomes = Counter(str(row.get("verdict") or "unknown")
                                     for row in broadcast_history)
        last = history[-1] if history else None
        reaction_observed = True if outcomes.get("landed", 0) else (False if history else None)
        sibling_radios = radios_by_ssid.get(ssid, []) if ssid else []
        engagement_details = []
        for run in history:
            run_report = run.get("report") if isinstance(run.get("report"), dict) else {}
            start = run_report.get("window_start")
            end = run.get("ts")
            client_mac = _mac(run.get("client"))
            device = timeline_devices.get(client_mac, {}) if client_mac else {}
            events = device.get("events", []) if isinstance(device, dict) else []
            client_events = []
            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                for event in events if isinstance(events, list) else []:
                    ts = event.get("ts") if isinstance(event, dict) else None
                    if (not isinstance(ts, (int, float)) or not start <= ts <= end
                            or event.get("kind") not in ("join", "roam")):
                        continue
                    client_events.append({
                        "ts": ts, "kind": event.get("kind"),
                        "bssid": _mac(event.get("bssid")), "from_bssid": _mac(event.get("from")),
                        "channel": event.get("ch"), "ssid": event.get("ssid"),
                    })
            discoveries = []
            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                for radio in sibling_radios:
                    first_seen = radio.get("first_seen")
                    if (radio.get("bssid") != mac and isinstance(first_seen, (int, float))
                            and start <= first_seen <= end):
                        discoveries.append({
                            "bssid": radio.get("bssid"), "channel": radio.get("channel"),
                            "first_seen": first_seen,
                        })
            transitions = [event for event in client_events
                           if event.get("bssid") and event.get("bssid") != mac
                           and (event.get("from_bssid") == mac or event.get("ssid") == ssid)]
            target_radio_events = [event for event in client_events
                                   if event.get("bssid") == mac]
            engagement_details.append({
                "id": run.get("engagement_id"), "ts": run.get("ts"),
                "client": run.get("client"), "broadcast": bool(run.get("broadcast")),
                "mode": run.get("mode"), "count": run.get("count"),
                "reconnect_channel": run.get("reconnect_channel"),
                "reconnect_scan": bool(run.get("reconnect_scan")),
                "fired": run.get("fired"), "verdict": run.get("verdict"),
                "true_count": run.get("true_count"), "harvests": run.get("harvests"),
                "client_events": client_events,
                "radio_transition_observed": transitions,
                "target_radio_events": target_radio_events,
                "radios_first_heard": discoveries,
            })

        result.append({
            "bssid": mac,
            "ssid": ssid or "(not observed)",
            "channel": ap.get("channel") or (last.get("channel") if last else None),
            "band": _band(ap.get("channel") or (last.get("channel") if last else None)),
            "security": ap.get("security"),
            "pmf": _pmf(ap.get("pmf")),
            "last_observed_age_seconds": ap.get("age_seconds"),
            "engagement_count": len(history),
            "last_engagement_ts": last.get("ts") if last else None,
            "outcomes": dict(sorted(outcomes.items())),
            "reaction_observed": reaction_observed,
            "same_ssid_radios_observed": sibling_radios,
            "clients_last_observed": clients_last_observed,
            "client_history": client_summaries,
            "broadcast_history": {
                "engagement_count": len(broadcast_history),
                "outcomes": dict(sorted(broadcast_outcomes.items())),
            },
            "engagements": engagement_details,
        })

    return {
        "generated_at": stamp,
        "target_count": len(result),
        "engagement_records": sum(len(histories.get(target, [])) for target in targets),
        "invalid_records": invalid_records,
        "targets": result,
    }


def report_from_files(*, aps_path: str = recon.APS_FILE,
                      clients_path: str = recon.CLIENTS_FILE, record_dir: str = "engagements",
                      timeline_path: str = recon.TIMELINE_FILE,
                      bssid: Optional[str] = None,
                      clock: Callable[[], float] = time.time) -> dict:
    with open(aps_path, "r", encoding="utf-8") as fh:
        aps_data = json.load(fh)
    try:
        with open(clients_path, "r", encoding="utf-8") as fh:
            clients_data = json.load(fh)
    except FileNotFoundError:
        clients_data = {}
    try:
        with open(timeline_path, "r", encoding="utf-8") as fh:
            timeline_data = json.load(fh)
    except FileNotFoundError:
        timeline_data = {}
    records = []
    invalid = 0
    if os.path.isdir(record_dir):
        for name in sorted(os.listdir(record_dir)):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(record_dir, name), "r", encoding="utf-8") as fh:
                    value = json.load(fh)
                if isinstance(value, dict):
                    records.append(value)
                else:
                    invalid += 1
            except (OSError, ValueError):
                invalid += 1
    return report_data(aps_data, records, clients_data=clients_data,
                       timeline_data=timeline_data, bssid=bssid,
                       now=clock(), invalid_records=invalid)


def publish_snapshot(data: dict, path: str = DEFAULT_SNAPSHOT_FILE) -> str:
    """Atomically publish Red's computed target report for read-only consumers."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    payload = dict(data)
    payload["schema_version"] = 1
    fd, temporary = tempfile.mkstemp(prefix=".target-intel-", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    return path


def refresh_records(*, record_dir: str = "engagements", bssid: Optional[str] = None,
                    frames_path: str = reader.FRAMES_LOG,
                    findings_path: str = reader.FINDINGS_LOG,
                    clock: Callable[[], float] = time.time) -> dict:
    """Reassess saved runs against current bridge logs and atomically update records."""
    target_filter = _mac(bssid) if bssid else None
    if bssid and target_filter is None:
        raise ValueError("BSSID must be a MAC address")
    result = {"updated": 0, "skipped": 0, "errors": []}
    if not os.path.isdir(record_dir):
        return result

    for name in sorted(os.listdir(record_dir)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(record_dir, name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                record = json.load(fh)
            if not isinstance(record, dict):
                result["skipped"] += 1
                continue
            target = _mac(record.get("target_bssid") or record.get("bssid"))
            if target_filter and target != target_filter:
                continue
            previous = record.get("report") if isinstance(record.get("report"), dict) else {}
            start = previous.get("window_start")
            eid = record.get("engagement_id")
            channel = record.get("channel")
            end = record.get("ts")
            if (not eid or not isinstance(start, (int, float)) or isinstance(start, bool)
                    or not target or not isinstance(channel, int)
                    or not isinstance(end, (int, float)) or isinstance(end, bool)):
                result["skipped"] += 1
                continue

            engagement = ActiveEngagement.from_params(eid, bssid=target, channel=channel)
            updated_report = reader.assess(
                engagement, frames_path=frames_path, findings_path=findings_path,
                sidecar_path=os.devnull, since=float(start), until=float(end))
            record.update({
                "verdict": updated_report.get("verdict"),
                "true_count": updated_report.get("true_count"),
                "harvests": updated_report.get("harvests"),
                "report": updated_report,
                "reassessed_at": clock(),
            })
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(record, fh, indent=2)
            os.replace(tmp, path)
            result["updated"] += 1
        except (OSError, ValueError, TypeError) as exc:
            result["errors"].append("%s: %s" % (name, exc))
    return result


def render_text(report: dict) -> str:
    lines = ["Red target report", "Engagement outcomes are observed results, not guarantees about future attempts."]
    lines.append("Targets: %d | saved engagements: %d | unreadable records: %d" % (
        report.get("target_count", 0), report.get("engagement_records", 0),
        report.get("invalid_records", 0)))
    targets = report.get("targets") or []
    if not targets:
        lines.append("No matching AP observations or engagement records.")
        return "\n".join(lines)
    for item in targets:
        lines.extend([
            "",
            "%s | %s | ch %s (%s)" % (item["ssid"], item["bssid"],
                                        item.get("channel") or "?", item.get("band")),
            "  Security: %s | PMF: %s | AP last observed: %s" % (
                item.get("security") or "unknown", item.get("pmf") or "unknown",
                ("%ss ago" % item["last_observed_age_seconds"])
                if isinstance(item.get("last_observed_age_seconds"), int) else "unknown"),
            "  Engagements: %d | outcomes: %s | reaction observed: %s" % (
                item["engagement_count"],
                ", ".join("%s %s" % pair for pair in item["outcomes"].items()) or "none",
                "yes" if item["reaction_observed"] is True else
                "no" if item["reaction_observed"] is False else "unknown"),
        ])
        radios = [radio for radio in (item.get("same_ssid_radios_observed") or [])
                  if radio.get("bssid") != item.get("bssid")]
        if radios:
            lines.append("  Other radios observed with this SSID:")
            for radio in radios:
                lines.append("    %s | ch %s (%s) | %s | PMF %s | RSSI %s | runs %s (%s)" % (
                    radio["bssid"], radio.get("channel") or "?", radio.get("band"),
                    radio.get("security") or "unknown", radio.get("pmf") or "unknown",
                    radio.get("rssi", "?"), radio.get("engagement_count", 0),
                    ", ".join("%s %s" % pair for pair in radio.get("outcomes", {}).items()) or "none"))
        if item.get("client_history"):
            lines.append("  Directed client history (last-observed data may be stale):")
            for client in item["client_history"]:
                lines.append("    %s | last seen %s | directed runs %s (%s) | harvests during runs %s" % (
                    client.get("mac"),
                    ("%ss ago" % client["last_observed_age_seconds"])
                    if isinstance(client.get("last_observed_age_seconds"), int) else "unknown",
                    client.get("engagement_count", 0),
                    ", ".join("%s %s" % pair for pair in client.get("outcomes", {}).items()) or "none",
                    client.get("harvests", 0)))
        broadcast = item.get("broadcast_history") or {}
        if broadcast.get("engagement_count"):
            lines.append("  Broadcast runs: %s (%s)" % (
                broadcast["engagement_count"],
                ", ".join("%s %s" % pair for pair in broadcast.get("outcomes", {}).items())))
        for run in item.get("engagements") or []:
            when = datetime.fromtimestamp(run["ts"]).astimezone().strftime("%Y-%m-%d %H:%M:%S") \
                if isinstance(run.get("ts"), (int, float)) else "time unknown"
            scope = "broadcast" if run.get("broadcast") else (run.get("client") or "no client")
            reconnect_note = (" | reconnect listen ch %s" % run["reconnect_channel"]
                              if run.get("reconnect_channel") is not None else "")
            if run.get("reconnect_scan"):
                reconnect_note = " | reconnect channel sweep"
            lines.append("  %s | %s | %s | %s x%s%s | observed %s frames | harvests %s" % (
                run.get("id") or "(unnamed)", when, scope, run.get("mode") or "?",
                run.get("count", "?"), reconnect_note,
                run.get("true_count", "?"), run.get("harvests", "?")))
            for radio in run.get("radios_first_heard") or []:
                lines.append("    AP first heard during run: %s | ch %s" % (
                    radio.get("bssid"), radio.get("channel") or "?"))
            for event in run.get("radio_transition_observed") or []:
                lines.append("    client %s observed joining %s | ch %s" % (
                    event.get("kind"), event.get("bssid"), event.get("channel") or "?"))
            for event in run.get("target_radio_events") or []:
                lines.append("    client %s observed on target radio | ch %s" % (
                    event.get("kind"), event.get("channel") or "?"))
            if (run.get("reconnect_scan") or run.get("reconnect_channel") is not None) \
                    and not run.get("radio_transition_observed"):
                lines.append("    client move: no transition to another radio recorded during this run")
    return "\n".join(lines)
