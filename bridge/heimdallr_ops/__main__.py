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

from . import __version__, engage, reader, recon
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
    p_recon.add_argument("--aps", default=recon.APS_FILE, help="Blue bridge AP snapshot JSON")
    p_recon.add_argument("--clients", default=recon.CLIENTS_FILE,
                         help="Blue bridge client snapshot JSON")
    p_recon.add_argument("--bssid", help="show one AP and clients last observed on it")
    p_recon.add_argument("--json", action="store_true", help="print the inventory as JSON")

    pe = sub.add_parser("engage", help="run one engagement end to end (pin, fire, assess, record)")
    _add_engagement(pe)
    pe.add_argument("--ssid", help="select a learned network name instead of --bssid")
    pe.add_argument("--aps", default=engage.APS_FILE, help="Blue bridge AP snapshot JSON")
    pe.add_argument("--client", help="target client/endpoint MAC (aireplay -c); directed shot")
    pe.add_argument("--broadcast", action="store_true",
                    help="target the whole network's clients (aireplay -a alone); higher collateral")
    pe.add_argument("--mode", choices=engage.MODES, default="auto",
                    help="auto = Red fires; manual = you fire; playbook = emit a Ragnar playbook")
    pe.add_argument("--count", type=int, default=engage.DEFAULT_COUNT,
                    help="deauth bursts (0 = continuous; cap %d)" % engage.MAX_COUNT)
    pe.add_argument("--adapter", help="wireless adapter to prepare temporarily for auto mode")
    pe.add_argument("--iface", help="use an already prepared monitor interface for auto mode")
    pe.add_argument("--dwell", type=float, default=engage.DEFAULT_DWELL_S,
                    help="seconds to wait after firing for the reconnect + harvest")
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
            print("error: provide one AP target with --bssid or --ssid", file=sys.stderr)
            return 2
        if args.channel is None:
            print("error: a target channel is required (or resolve it with --ssid)", file=sys.stderr)
            return 2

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
            eng, client=args.client, broadcast=args.broadcast, mode=args.mode, count=args.count,
            iface=iface, adapter=adapter, dwell_s=args.dwell, fire_secs=args.fire_secs,
            assume_yes=args.yes,
            aps_path=args.aps, record_dir=args.record_dir, playbook_out=args.playbook_out)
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
