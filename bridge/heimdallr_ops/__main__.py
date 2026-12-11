"""heimdallr_ops CLI — drive the focus-request file and read the Overwatch verdict.

    sudo python3 -m heimdallr_ops focus   --id eng-1 --bssid <AP> --channel 157 [--secs 600]
    sudo python3 -m heimdallr_ops release
         python3 -m heimdallr_ops assess  --id eng-1 --bssid <AP> --channel 157

``focus`` / ``release`` write the root-owned focus-request file (run as root on the
Pi). ``assess`` reads the bridge's logs and prints the verdict report as JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import __version__, engage, reader, recon, report as target_report
from .engagement import ActiveEngagement


def _add_engagement(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="engagement id (1-64 of A-Z a-z 0-9 . _ : -)")
    p.add_argument("--bssid", help="target AP BSSID")
    p.add_argument("--channel", type=int, help="target channel (1-14 or 32-177)")


def _choose_ssid_radio(matches: list[dict]) -> Optional[dict]:
    print("This SSID is present on multiple AP radios; choose one BSSID/channel:")
    for index, ap in enumerate(matches, 1):
        print("  %d) %s  ch %s  RSSI %s" % (
            index, ap["bssid"], ap.get("channel") or "?", ap.get("rssi", "?")))
    try:
        answer = input("radio number (or q to cancel): ").strip().lower()
    except EOFError:
        answer = "q"
    if answer == "q":
        print("selection cancelled")
        return None
    if not answer.isdigit() or not 1 <= int(answer) <= len(matches):
        print("invalid radio selection")
        return None
    return matches[int(answer) - 1]


def _choose_ap(report: dict) -> Optional[dict]:
    matches = report.get("aps") or []
    if not matches:
        print("No AP observations are available; run `ops recon` first.")
        return None
    print("Choose an observed AP radio:")
    for index, item in enumerate(matches, 1):
        age = item.get("age_seconds")
        age_text = "%ss ago" % age if isinstance(age, int) else "time unknown"
        print("  %d) %s | %s | ch %s | RSSI %s | heard %s" % (
            index, item.get("ssid"), item.get("bssid"), item.get("channel") or "?",
            item.get("rssi", "?"), age_text))
    try:
        answer = input("AP number (or q to cancel): ").strip().lower()
    except EOFError:
        answer = "q"
    if answer == "q":
        print("selection cancelled")
        return None
    if not answer.isdigit() or not 1 <= int(answer) <= len(matches):
        print("invalid AP selection")
        return None
    return matches[int(answer) - 1]


def _choose_client(ap: dict) -> Optional[tuple[Optional[str], bool]]:
    clients = ap.get("clients_last_observed") or []
    print("Choose a client last observed on this AP, or explicitly choose broadcast:")
    print("Client entries are historical observations, not proof of current association.")
    for index, item in enumerate(clients, 1):
        age = item.get("age_seconds")
        age_text = "%ss ago" % age if isinstance(age, int) else "time unknown"
        print("  %d) %s | RSSI %s | last observed %s" % (
            index, item.get("mac"), item.get("rssi", "?"), age_text))
    print("  b) Broadcast to all clients on this AP")
    print("  m) Enter a client MAC manually")
    try:
        answer = input("client number, b, m, or q to cancel: ").strip().lower()
    except EOFError:
        answer = "q"
    if answer == "q":
        print("selection cancelled")
        return None
    if answer == "b":
        return None, True
    if answer == "m":
        try:
            client = input("client MAC: ").strip()
        except EOFError:
            return None
        return client, False
    if answer.isdigit() and 1 <= int(answer) <= len(clients):
        return clients[int(answer) - 1].get("mac"), False
    print("invalid client selection")
    return None


def _choose_count(*, default: int = engage.DEFAULT_COUNT,
                  fire_secs: int = engage.DEFAULT_FIRE_SECS) -> Optional[int]:
    print("Deauthentication count: 1-%d bursts; 0 runs continuously for %d seconds." % (
        engage.MAX_COUNT, fire_secs))
    while True:
        try:
            answer = input("count [%d] (or q to cancel): " % default).strip().lower()
        except EOFError:
            answer = "q"
        if answer == "q":
            print("selection cancelled")
            return None
        if not answer:
            return default
        if answer.isdigit() and int(answer) <= engage.MAX_COUNT:
            return int(answer)
        print("enter 0-%d, or q to cancel" % engage.MAX_COUNT)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="heimdallr_ops",
                                 description="Overwatch consumer for the Heimdallr bridge")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    pf = sub.add_parser("focus", help="pin the sensor on the engagement's channel")
    _add_engagement(pf)
    pf.add_argument("--secs", type=int, default=600, help="hold duration (10-36000, default 600)")
    pf.add_argument("--path", default=reader.FOCUS_REQUEST)

    prl = sub.add_parser("release", help="release the pin")
    prl.add_argument("--path", default=reader.FOCUS_REQUEST)

    pa = sub.add_parser("assess", help="read the logs and print a verdict report")
    _add_engagement(pa)
    pa.add_argument("--frames", default=reader.FRAMES_LOG)
    pa.add_argument("--findings", default=reader.FINDINGS_LOG)
    pa.add_argument("--sidecar", help="override the overwatch sidecar path")

    p_recon = sub.add_parser("recon", help="show Heimdallr's passive AP/client inventory")
    p_recon.add_argument("--aps", default=recon.APS_FILE, help="bridge AP snapshot JSON")
    p_recon.add_argument("--clients", default=recon.CLIENTS_FILE,
                         help="bridge client snapshot JSON")
    p_recon.add_argument("--bssid", help="show one AP and clients last observed on it")
    p_recon.add_argument("--json", action="store_true", help="print the inventory as JSON")

    p_report = sub.add_parser("report", help="summarize observed targets and saved engagements")
    p_report.add_argument("--aps", default=recon.APS_FILE, help="bridge AP snapshot JSON")
    p_report.add_argument("--clients", default=recon.CLIENTS_FILE,
                          help="bridge client snapshot JSON")
    p_report.add_argument("--record-dir", default=engage.DEFAULT_RECORD_DIR,
                          help="directory of saved Red engagement records")
    p_report.add_argument("--bssid", help="show one target radio")
    p_report.add_argument("--json", action="store_true", help="print the report as JSON")
    p_report.add_argument("--refresh", action="store_true",
                          help="reassess saved runs from current bridge logs and update their records")
    p_report.add_argument("--frames", default=reader.FRAMES_LOG, help="bridge frame log")
    p_report.add_argument("--findings", default=reader.FINDINGS_LOG, help="bridge findings log")
    p_report.add_argument("--publish", action="store_true",
                          help="write the computed report for the Heimdallr web view")
    p_report.add_argument("--publish-file", default=target_report.DEFAULT_SNAPSHOT_FILE,
                          help="published report path (used with --publish)")

    pe = sub.add_parser("engage", help="run one engagement end to end (pin, fire, assess, record)")
    _add_engagement(pe)
    pe.add_argument("--ssid", help="select a learned network name instead of --bssid")
    pe.add_argument("--aps", default=engage.APS_FILE, help="bridge AP snapshot JSON")
    pe.add_argument("--clients", default=recon.CLIENTS_FILE,
                    help="client observations used by guided selection")
    pe.add_argument("--client", help="target client/endpoint MAC (aireplay -c); directed shot")
    pe.add_argument("--broadcast", action="store_true",
                    help="target the whole network's clients (aireplay -a alone); higher collateral")
    pe.add_argument("--mode", choices=engage.MODES, default="auto",
                    help="auto = Red fires; manual = you fire; playbook = emit a Ragnar playbook")
    pe.add_argument("--count", type=int, default=None,
                    help="deauth bursts (0 = continuous; cap %d; guided default %d)" % (
                        engage.MAX_COUNT, engage.DEFAULT_COUNT))
    pe.add_argument("--adapter", help="wireless adapter to prepare temporarily for auto mode")
    pe.add_argument("--iface", help="use an already prepared monitor interface for auto mode")
    pe.add_argument("--dwell", type=float, default=engage.DEFAULT_DWELL_S,
                    help="seconds to wait after firing for the reconnect + harvest")
    pe.add_argument("--reconnect-channel", type=int,
                    help="after the initial burst, retune the sensor here while remaining bursts continue")
    pe.add_argument("--reconnect-scan", action="store_true",
                    help="after the initial burst, sweep channels outside the sensor plan while remaining bursts continue")
    pe.add_argument("--fire-secs", type=int, default=engage.DEFAULT_FIRE_SECS, dest="fire_secs",
                    help="duration of a continuous (count 0) burst before it is stopped")
    pe.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    pe.add_argument("--record-dir", default=engage.DEFAULT_RECORD_DIR, dest="record_dir",
                    help="where to write the engagement record")
    pe.add_argument("--playbook-out", dest="playbook_out", help="playbook mode output path")

    args = ap.parse_args(argv)

    if args.cmd == "release":
        reader.release_focus(args.path)
        print("focus released")
        return 0

    if args.cmd == "recon":
        try:
            report = recon.report_from_files(aps_path=args.aps, clients_path=args.clients,
                                             bssid=args.bssid)
        except (OSError, ValueError) as exc:
            print("could not read recon data: %s" % exc, file=sys.stderr)
            return 2
        print(json.dumps(report, indent=2) if args.json else recon.render_text(report))
        return 0

    if args.cmd == "report":
        if args.refresh:
            try:
                refreshed = target_report.refresh_records(
                    record_dir=args.record_dir, bssid=args.bssid,
                    frames_path=args.frames, findings_path=args.findings)
            except (OSError, ValueError) as exc:
                print("could not refresh engagement records: %s" % exc, file=sys.stderr)
                return 2
            print("Reassessed %d record(s); skipped %d without required metadata." % (
                refreshed["updated"], refreshed["skipped"]))
            for error in refreshed["errors"]:
                print("refresh warning: %s" % error, file=sys.stderr)
        try:
            data = target_report.report_from_files(
                aps_path=args.aps, clients_path=args.clients,
                record_dir=args.record_dir, bssid=args.bssid)
        except (OSError, ValueError) as exc:
            print("could not build target report: %s" % exc, file=sys.stderr)
            return 2
        if args.publish:
            try:
                published = data if args.bssid is None else target_report.report_from_files(
                    aps_path=args.aps, clients_path=args.clients, record_dir=args.record_dir)
                target_report.publish_snapshot(published, args.publish_file)
            except OSError as exc:
                print("could not publish target report: %s" % exc, file=sys.stderr)
                return 2
        print(json.dumps(data, indent=2) if args.json else target_report.render_text(data))
        if args.publish:
            print("Published Target Intel snapshot: %s" % args.publish_file, file=sys.stderr)
        return 0

    if args.cmd == "engage":
        if args.ssid and args.bssid:
            print("error: choose either --ssid or --bssid", file=sys.stderr)
            return 2
        if args.ssid:
            try:
                matches = engage.resolve_ssid_targets(args.ssid, aps_path=args.aps)
            except (OSError, ValueError) as exc:
                print("could not resolve SSID from AP observations: %s" % exc, file=sys.stderr)
                return 2
            if args.channel is not None:
                matches = [ap for ap in matches if ap.get("channel") == args.channel]
            if not matches:
                suffix = " on channel %s" % args.channel if args.channel is not None else ""
                print("error: no AP radio found for SSID %r%s; use recon to review observed APs" % (
                    args.ssid, suffix), file=sys.stderr)
                return 2
            selected = matches[0] if len(matches) == 1 else _choose_ssid_radio(matches)
            if selected is None:
                return 1
            args.bssid = selected["bssid"]
            args.channel = selected.get("channel")
        elif not args.bssid:
            try:
                inventory = recon.report_from_files(aps_path=args.aps, clients_path=args.clients)
            except (OSError, ValueError) as exc:
                print("could not read recon inventory: %s" % exc, file=sys.stderr)
                return 2
            selected = _choose_ap(inventory)
            if selected is None:
                return 1
            args.bssid = selected["bssid"]
            args.channel = selected.get("channel")
        elif args.channel is None:
            selected = engage.resolve_bssid_target(args.bssid, aps_path=args.aps)
            if selected:
                args.channel = selected.get("channel")
        if args.channel is None:
            print("error: a channel is required; choose an observed AP or provide --channel", file=sys.stderr)
            return 2

        if args.mode != "playbook" and not args.client and not args.broadcast:
            try:
                inventory = recon.report_from_files(aps_path=args.aps, clients_path=args.clients,
                                                    bssid=args.bssid)
            except (OSError, ValueError) as exc:
                print("could not read client observations: %s" % exc, file=sys.stderr)
                return 2
            selected_ap = next(iter(inventory.get("aps") or []), None)
            if selected_ap is None:
                print("error: no recon entry for this AP; use --client or --broadcast", file=sys.stderr)
                return 2
            scope = _choose_client(selected_ap)
            if scope is None:
                return 1
            args.client, args.broadcast = scope

        count = args.count
        if args.mode != "playbook" and count is None:
            count = _choose_count(fire_secs=args.fire_secs)
            if count is None:
                return 1
        elif count is None:
            count = engage.DEFAULT_COUNT

        eng = ActiveEngagement.from_params(args.id, bssid=args.bssid, channel=args.channel)
        if args.adapter and args.iface:
            print("error: choose --adapter (temporary monitor setup) or --iface (already monitor mode)",
                  file=sys.stderr)
            return 2
        if args.adapter and args.mode != "auto":
            print("error: --adapter is only used with --mode auto", file=sys.stderr)
            return 2
        adapter = args.adapter
        iface = args.iface
        if args.mode == "auto" and not adapter and not iface:
            try:
                interfaces = engage.wireless.list_interfaces()
            except (OSError, RuntimeError) as exc:
                print("could not list wireless interfaces: %s" % exc, file=sys.stderr)
                return 2
            adapter = engage.wireless.choose_adapter(interfaces)
            if adapter is None:
                return 1
        if adapter:
            iface = adapter
        elif not iface:
            iface = engage.DEFAULT_IFACE
        result = engage.run_engagement(
            eng, client=args.client, broadcast=args.broadcast, mode=args.mode, count=count,
            iface=iface, adapter=adapter, reconnect_channel=args.reconnect_channel,
            reconnect_scan=args.reconnect_scan,
            dwell_s=args.dwell, fire_secs=args.fire_secs,
            assume_yes=args.yes,
            aps_path=args.aps, record_dir=args.record_dir, playbook_out=args.playbook_out)
        if result.get("status") == "done":
            try:
                snapshot = target_report.report_from_files(
                    aps_path=args.aps, clients_path=args.clients, record_dir=args.record_dir)
                target_report.publish_snapshot(snapshot)
            except (OSError, ValueError) as exc:
                print("target intel snapshot update warning: %s" % exc, file=sys.stderr)
        return {"invalid": 2, "aborted": 1, "fire-failed": 2}.get(result["status"], 0)

    eng = ActiveEngagement.from_params(args.id, bssid=args.bssid, channel=args.channel)

    if args.cmd == "focus":
        try:
            req = reader.request_focus(eng, secs=args.secs, path=args.path)
        except ValueError as exc:
            print("invalid focus request: %s" % exc, file=sys.stderr)
            return 2
        print("focus requested: %s" % json.dumps(req))
        return 0

    if args.cmd == "assess":
        report = reader.assess(eng, frames_path=args.frames, findings_path=args.findings,
                               sidecar_path=args.sidecar)
        print(json.dumps(report, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
