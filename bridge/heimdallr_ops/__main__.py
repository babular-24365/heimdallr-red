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

from . import __version__, reader
from .engagement import ActiveEngagement


def _add_engagement(p: argparse.ArgumentParser) -> None:
    p.add_argument("--id", required=True, help="engagement id (1-64 of A-Z a-z 0-9 . _ : -)")
    p.add_argument("--bssid", help="target AP BSSID")
    p.add_argument("--channel", type=int, help="target channel (1-14 or 32-177)")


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

    args = ap.parse_args(argv)

    if args.cmd == "release":
        reader.release_focus(args.path)
        print("focus released")
        return 0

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
