"""Red-side consumer: drive the focus-request file and read the bridge's tagged
output into an Overwatch verdict.

The Blue bridge (0.20.0+) is the sensor reader; this module is the offensive
consumer across the agreed seam (docs/OVERWATCH.md, docs/RED-TO-BLUE.md):

  * :func:`request_focus` / :func:`release_focus` write
    ``/var/lib/heimdallr/focus-request.json`` — pin the sensor to the engagement's
    channel and have the bridge tag its output with ``engagement_id``.
  * :func:`assess` reads the two logs the bridge writes:
      - ``frames.jsonl`` (``df`` lines) → per-frame Overwatch telemetry + the live,
        count-summed flood size (:class:`~heimdallr_ops.ops_mode.OverwatchSummary`);
      - the findings log → the verdict signals: ``handshake_harvest`` = the target
        dropped (**landed**); the end-of-flood ``deauth_flood`` summary
        (``"ended": true``) = the authoritative true size.

The verdict follows the Blue-agreed logic: a client reaction (harvest) = landed; a
flood with no reaction = PMF held (no-op); on a wide 5 GHz channel a no-reaction
result is labelled honestly, since the sensor is 20 MHz and may not hear the client.

Paths default to the bridge's; override them in tests. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
from typing import Iterable, Iterator, Optional

from .engagement import ActiveEngagement
from . import ops_mode

FOCUS_REQUEST = "/var/lib/heimdallr/focus-request.json"
FRAMES_LOG = "/var/lib/heimdallr/frames.jsonl"
FINDINGS_LOG = "/var/log/ragnar/heimdallr.jsonl"
STATUS_FILE = "/var/lib/heimdallr/status.json"

HARVEST_DETECTOR = "handshake_harvest"
FLOOD_DETECTOR = "deauth_flood"

# Blue's validation (docs/RED-TO-BLUE.md): id 1-64 of these chars, channel 1-14 or 32-177.
_EID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_SECS_MIN, _SECS_MAX, _SECS_DEFAULT = 10, 36000, 600


def _valid_channel(ch: object) -> bool:
    return isinstance(ch, int) and not isinstance(ch, bool) and (1 <= ch <= 14 or 32 <= ch <= 177)


# --------------------------------------------------------------------------- focus file

def _atomic_write_json(path: str, obj: dict) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, separators=(",", ":"))
    os.replace(tmp, path)


def request_focus(engagement: ActiveEngagement, secs: int = _SECS_DEFAULT,
                  path: str = FOCUS_REQUEST) -> dict:
    """Write the focus-request file to pin the sensor on the engagement's channel.

    Validates the way the bridge does (so a bad request fails here, not silently on
    the bridge). Rewriting with a changed body renews the pin. Needs write access to
    the (root-owned) bridge directory — run as root on the Pi.
    """
    if not (engagement.engagement_id and _EID_RE.match(engagement.engagement_id)):
        raise ValueError("engagement_id must be 1-64 of A-Z a-z 0-9 . _ : -")
    if not _valid_channel(engagement.channel):
        raise ValueError("channel must be 1-14 or 32-177")
    secs = min(max(int(secs), _SECS_MIN), _SECS_MAX)
    req = {"engagement_id": engagement.engagement_id, "channel": engagement.channel, "secs": secs}
    if engagement.bssid:
        req["bssid"] = engagement.bssid
    _atomic_write_json(path, req)
    return req


def request_sweep(engagement: ActiveEngagement, *, sweep_s: int = 5,
                  secs: int = _SECS_DEFAULT, path: str = FOCUS_REQUEST) -> dict:
    """Ask the bridge for a bounded sweep outside the sensor's normal channel plan."""
    if not (engagement.engagement_id and _EID_RE.match(engagement.engagement_id)):
        raise ValueError("engagement_id must be 1-64 of A-Z a-z 0-9 . _ : -")
    if not isinstance(sweep_s, int) or isinstance(sweep_s, bool) or not 5 <= sweep_s <= 3600:
        raise ValueError("sweep_s must be 5-3600")
    secs = min(max(int(secs), _SECS_MIN), _SECS_MAX)
    req = {"engagement_id": engagement.engagement_id, "scan_sweep_s": sweep_s,
           "secs": secs}
    if engagement.bssid:
        req["bssid"] = engagement.bssid
    _atomic_write_json(path, req)
    return req


def release_focus(path: str = FOCUS_REQUEST) -> None:
    """Release the pin. Writes ``{"off": true}`` (the bridge also accepts deleting the
    file); writing is safer than unlink when another engagement might be mid-write."""
    _atomic_write_json(path, {"off": True})


# --------------------------------------------------------------------------- reading logs

def _parse_line(text: str) -> Optional[dict]:
    brace = text.find("{")
    if brace < 0:
        return None
    try:
        rec = json.loads(text[brace:])
    except ValueError:
        return None
    return rec if isinstance(rec, dict) else None


def iter_jsonl(path: str) -> Iterator[dict]:
    """Yield parsed JSON objects from a .jsonl file; tolerant of blank/partial lines.
    Missing file yields nothing (the bridge may not have written it yet)."""
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return
    with fh:
        for line in fh:
            rec = _parse_line(line)
            if rec is not None:
                yield rec


def _mac(value: object) -> Optional[str]:
    if value in (None, ""):
        return None
    return str(value).strip().lower() or None


def in_scope(record: dict, engagement: ActiveEngagement) -> bool:
    """A frame/finding belongs to this engagement if the bridge tagged it with our
    ``engagement_id``, or (untagged — focus not active yet, or an older line) it names
    the target BSSID in its ``bssid`` / ``src`` / ``target``."""
    if record.get("engagement_id") == engagement.engagement_id:
        return True
    target = engagement.bssid
    if not target:
        return False
    return target in (_mac(record.get("bssid")), _mac(record.get("src")), _mac(record.get("target")))


def _in_window(record: dict, since: Optional[float], until: Optional[float] = None,
               *, timestamp: str = "ts") -> bool:
    """Keep records whose event time falls within this run's time bounds.

    Blue can write an ended flood summary well after its frames were observed. Those
    summaries carry ``started`` for the event time, so callers should use it instead
    of the later write timestamp when deciding which engagement owns the event.
    """
    if since is None and until is None:
        return True
    ts = record.get(timestamp)
    if timestamp == "rx_ts" and ts is None:
        ts = record.get("ts")  # older bridge frame-log compatibility
    elif timestamp != "ts" and ts is None:
        ts = record.get("ts")
    if not isinstance(ts, (int, float)) or isinstance(ts, bool):
        return False
    if since is not None and ts < since:
        return False
    if until is not None and ts > until:
        return False
    return True


def scan_findings(records: Iterable[dict], engagement: ActiveEngagement,
                  since: Optional[float] = None, until: Optional[float] = None) -> dict:
    """Pull the verdict signals from the findings log: in-scope ``handshake_harvest``
    (the target dropped) and ``deauth_flood`` (live, and end-of-flood summaries with
    the authoritative size)."""
    harvests = 0
    floods = 0
    flood_summaries: list[dict] = []
    for r in records:
        event_time = "started" if r.get("detector") == FLOOD_DETECTOR and r.get("ended") else "ts"
        if not _in_window(r, since, until, timestamp=event_time) or not in_scope(r, engagement):
            continue
        detector = r.get("detector")
        if detector == HARVEST_DETECTOR:
            harvests += 1
        elif detector == FLOOD_DETECTOR:
            if r.get("ended"):
                flood_summaries.append(r)
            else:
                floods += 1
    return {"harvests": harvests, "floods": floods, "flood_summaries": flood_summaries}


def _summary_true_count(summary, scan: dict) -> int:
    """Authoritative flood size: the largest end-of-flood summary ``frames`` if any
    landed, else the live count-summed total from the frame log."""
    best = summary.target_deauths
    for s in scan["flood_summaries"]:
        frames = s.get("frames")
        if isinstance(frames, int) and frames > best:
            best = frames
    return best


def final_verdict(summary, scan: dict, channel: Optional[int]) -> tuple[str, Optional[str]]:
    """Reconcile the frame summary with the findings scan into (verdict, note).

    - a harvest (client dropped) anywhere in scope → ``landed``
    - else any attack frames / floods seen → ``no-op``; on a wide-capable 5 GHz
      channel this carries the 20 MHz honesty note instead of a flat "PMF held"
    - else → ``no-signal``
    """
    if scan["harvests"] > 0:
        return "landed", None
    if summary.target_deauths > 0 or scan["floods"] or scan["flood_summaries"]:
        if isinstance(channel, int) and channel > 14:
            return "no-op", "no reaction observed (sensor is 20 MHz; client side may be unheard on wide channels)"
        return "no-op", None
    return "no-signal", None


def assess(engagement: ActiveEngagement,
           frames_path: str = FRAMES_LOG,
           findings_path: str = FINDINGS_LOG,
           sidecar_path: Optional[str] = None,
           since: Optional[float] = None,
           until: Optional[float] = None) -> dict:
    """Read the bridge's logs for this engagement and return a verdict report.

    Writes the per-frame Overwatch sidecar as a side effect (``run``). Reads the whole
    files once — call it after an engagement, or poll it during one.
    """
    scoped_frames = [r for r in iter_jsonl(frames_path)
                     if r.get("t") == "df" and _in_window(r, since, until, timestamp="rx_ts")
                     and in_scope(r, engagement)]
    summary = ops_mode.run(scoped_frames, engagement,
                           sidecar_path=sidecar_path or engagement.sidecar_path())
    scan = scan_findings(iter_jsonl(findings_path), engagement, since=since, until=until)
    verdict, note = final_verdict(summary, scan, engagement.channel)
    report = {
        "engagement_id": engagement.engagement_id,
        "bssid": engagement.bssid,
        "channel": engagement.channel,
        "verdict": verdict,
        "true_count": _summary_true_count(summary, scan),
        "harvests": scan["harvests"],
        "floods": scan["floods"],
        "flood_summaries": len(scan["flood_summaries"]),
        "target_records": summary.target_records,
        "target_deauths_live": summary.target_deauths,
        "reaction_frames": summary.reactions,
        "collateral_frames": summary.collateral_frames,
        "reason_codes": dict(summary.reason_codes),
    }
    if since is not None:
        report["window_start"] = since
    if until is not None:
        report["window_end"] = until
    if note:
        report["note"] = note
    return report
