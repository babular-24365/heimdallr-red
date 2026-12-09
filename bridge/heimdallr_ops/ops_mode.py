"""Relabel the sensor stream as attack telemetry and write the overwatch sidecar.

This is the bulk of the work (docs/OVERWATCH.md §4.2). In ops mode the bridge keeps
reading the XIAO exactly as on the defensive side, but:

  * relabels a frame about the target as "my attack landed" rather than "I am under
    attack";
  * tags each observed frame by its relation to the active engagement's target
    (:class:`Relation`);
  * appends a compact record to ``data/engagements/<id>.overwatch.jsonl`` and feeds
    the live Overwatch panel (:func:`stream`);
  * summarises the run into a landed / PMF-held / no-signal verdict
    (:class:`OverwatchSummary`) — the same discriminator the purple-loop bench used:
    *deauth frames on the target + a client reaction = landed; frames but no reaction
    = PMF held.*

Input frames are plain dicts in Heimdallr's existing JSONL shape. Field access is
tolerant of key aliases (``src``/``source``/``sa`` …) so this works against the live
stream without re-forking Blue's parser.

Channel pin (OVERWATCH.md): in ops mode the engagement's channel is known up front,
so a dedicated overwatch sensor can park on :func:`channel_pin` for the run — a clean
fixed vantage, independent of the attack radio.

NB on counts: Blue's defensive findings report the frame count in the window when the
alert *fired*, which understates a flood (see the red-tuning-finding-review). This
module instead tallies **every** frame it writes to the sidecar, so
:class:`OverwatchSummary` counts are true totals, not a trigger snapshot.
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Iterator

from .engagement import ActiveEngagement

_BROADCAST = "ff:ff:ff:ff:ff:ff"

# Management-frame subtypes that are "the attack" (deauth / disassoc), by the
# string labels and 802.11 subtype codes the sensor may report.
_DEAUTH_SUBTYPES = frozenset(
    {"deauth", "deauthentication", "disassoc", "disassociation", "0x0c", "0x0a", "12", "10"}
)


class Relation(str, Enum):
    """How an observed frame relates to the active engagement's scope."""

    TARGET = "target"          # in-scope BSSID / the thing we are attacking
    REACTION = "reaction"      # a target client's response (drop, reconnect, roam)
    COLLATERAL = "collateral"  # another BSSID — bleed, surfaced as a safety signal


_ROLE_BY_RELATION = {
    Relation.TARGET: "attack",
    Relation.REACTION: "client_reaction",
    Relation.COLLATERAL: "collateral",
}


def _first(frame: dict, *keys: str) -> object:
    for key in keys:
        if key in frame and frame[key] not in (None, ""):
            return frame[key]
    return None


def _mac(value: object) -> str | None:
    if value in (None, ""):
        return None
    return str(value).strip().lower() or None


def _as_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(str(value).strip(), 0) if isinstance(value, str) else int(value)
    except (TypeError, ValueError):
        return None


def _as_bool(value: object) -> bool | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on", "required", "enabled"):
        return True
    if text in ("0", "false", "no", "off", "none", "disabled"):
        return False
    return None


def _frame_count(frame: dict) -> int:
    """How many deauths one record stands for. A real ``df`` line carries ``count``
    (a flood reports many frames in one line); absent or bad means a single frame."""
    n = _as_int(_first(frame, "count"))
    return n if n and n > 0 else 1


def _frame_bssid(frame: dict) -> str | None:
    return _mac(_first(frame, "bssid", "bss", "ap"))


def _is_deauth_like(frame: dict) -> bool:
    subtype = _first(frame, "sub", "subtype", "type", "ftype")
    if subtype is not None and str(subtype).strip().lower() in _DEAUTH_SUBTYPES:
        return True
    # Fall back to "has a deauth/disassoc reason code" when subtype is absent.
    label = str(_first(frame, "detector", "event") or "").lower()
    return "deauth" in label or "disassoc" in label


def _direction(frame: dict, bssid: str | None) -> str:
    dst = _mac(_first(frame, "dst", "destination", "receiver", "da", "addr1"))
    src = _mac(_first(frame, "src", "source", "transmitter", "sa", "addr2"))
    if dst == _BROADCAST:
        return "broadcast"
    if bssid is not None and src == bssid:
        return "ap_to_client"
    if bssid is not None and dst == bssid:
        return "client_to_ap"
    return "unknown"


def classify(frame: dict, engagement: ActiveEngagement) -> Relation:
    """Classify one parsed management frame relative to the engagement.

    - Frame about the target BSSID and a deauth/disassoc → ``TARGET`` (our attack).
    - Frame about the target BSSID, anything else → ``REACTION`` (client response:
      reassoc, auth, handshake, data).
    - Frame about a different BSSID → ``COLLATERAL`` (bleed / safety signal).

    When no target BSSID is known, scope falls back to the channel; when neither is
    known, deauth-like frames are ``TARGET`` and the rest ``REACTION``.
    """
    bssid = _frame_bssid(frame)
    target = engagement.bssid

    if target is not None and bssid is not None:
        if bssid == target:
            return Relation.TARGET if _is_deauth_like(frame) else Relation.REACTION
        return Relation.COLLATERAL

    channel = _as_int(_first(frame, "channel", "chan", "ch"))
    if engagement.channel is not None and channel is not None:
        if channel == engagement.channel:
            return Relation.TARGET if _is_deauth_like(frame) else Relation.REACTION
        return Relation.COLLATERAL

    return Relation.TARGET if _is_deauth_like(frame) else Relation.REACTION


def to_telemetry(
    frame: dict,
    engagement: ActiveEngagement,
    *,
    now: float | None = None,
    relation: Relation | None = None,
) -> dict:
    """Turn a parsed sensor frame into an overwatch telemetry record.

    Reuses Heimdallr's JSONL fields (sender, BSSID, reason, RSSI, channel, sequence,
    PMF) and adds ``engagement_id``, ``relation``, ``role``, ``direction`` and
    ``in_scope``.
    """
    if relation is None:
        relation = classify(frame, engagement)
    bssid = _frame_bssid(frame)
    return {
        "ts": round(time.time() if now is None else now, 3),
        "engagement_id": engagement.engagement_id,
        "relation": relation.value,
        "role": _ROLE_BY_RELATION[relation],
        "direction": _direction(frame, bssid),
        "bssid": bssid,
        "src": _mac(_first(frame, "src", "source", "transmitter", "sa", "addr2")),
        "dst": _mac(_first(frame, "dst", "destination", "receiver", "da", "addr1")),
        "subtype": _first(frame, "sub", "subtype", "type", "ftype"),
        "count": _frame_count(frame),
        "reason": _as_int(_first(frame, "reason", "reason_code")),
        "rssi": _as_int(_first(frame, "rssi", "signal")),
        "channel": _as_int(_first(frame, "channel", "chan", "ch")),
        "seq": _as_int(_first(frame, "seq", "sequence", "seq_num")),
        "pmf": _as_bool(_first(frame, "pmf", "protected", "mfp", "prot")),
        "in_scope": relation in (Relation.TARGET, Relation.REACTION),
    }


def channel_pin(engagement: ActiveEngagement) -> int | None:
    """Channel the overwatch sensor should park on for this engagement.

    A dedicated overwatch sensor sits on the target channel for a clean, fixed vantage
    independent of the attack radio. Returns ``None`` when the channel is unknown (then
    the sensor keeps its own scan).
    """
    return engagement.channel


@dataclass
class OverwatchSummary:
    """Rollup of an overwatch run, with a landed / protected verdict.

    ``target_deauths`` sums each record's ``count``, so it is the TRUE number of deauth
    frames on air — the figure Blue's live finding understates (it reports the 10 s
    window count at the instant the alert fires, ~20-30x low). Blue's end-of-flood
    summary finding (``"ended": true``, bridge 0.19.0+) carries the same true total and
    is authoritative when Overwatch also reads the findings log; this frame-summed count
    is the live running figure before that summary lands (~30-60 s after the attack ends).

    PMF enforcement is NOT read from a frame's protected bit (a spoofed deauth is
    unprotected regardless). It is inferred from the verdict: a flood with no client
    reaction = PMF held, exactly as Blue confirms.
    """

    frames: int = 0                 # overwatch records processed (lines)
    target_records: int = 0         # df lines about the target
    target_deauths: int = 0         # SUM of per-line count = true flood size
    reactions: int = 0              # target client responses (reconnect/handshake/roam)
    collateral_frames: int = 0      # frames on other BSSIDs (bleed)
    reason_codes: Counter = field(default_factory=Counter)

    def update(self, record: dict) -> None:
        self.frames += 1
        relation = record.get("relation")
        if relation == Relation.TARGET.value:
            n = record.get("count") or 1
            self.target_records += 1
            self.target_deauths += n
            reason = record.get("reason")
            if reason is not None:
                self.reason_codes[reason] += n
        elif relation == Relation.REACTION.value:
            self.reactions += 1
        elif relation == Relation.COLLATERAL.value:
            self.collateral_frames += 1

    def verdict(self) -> str:
        """Human verdict mirroring the purple-loop cells (Blue-endorsed).

        - no target deauths seen             → ``"no-signal"`` (the sensor genuinely saw
          no target frames — off-channel, or nothing radiated)
        - target deauths + a client reaction → ``"landed"`` (target dropped/reconnected)
        - target deauths, no reaction        → ``"no-op"`` (PMF held)
        """
        if self.target_deauths == 0:
            return "no-signal"
        if self.reactions > 0:
            return "landed"
        return "no-op"

    def as_dict(self) -> dict:
        return {
            "frames": self.frames,
            "target_records": self.target_records,
            "target_deauths": self.target_deauths,
            "reactions": self.reactions,
            "collateral_frames": self.collateral_frames,
            "reason_codes": dict(self.reason_codes),
            "verdict": self.verdict(),
        }


def stream(
    frames: Iterable[dict],
    engagement: ActiveEngagement,
    *,
    now: float | None = None,
) -> Iterator[dict]:
    """Yield overwatch telemetry records for each parsed sensor frame.

    This is the live-panel feed: it does not write anything. Pair it with
    :func:`run` to also persist the sidecar.
    """
    for frame in frames:
        yield to_telemetry(frame, engagement, now=now)


def run(
    frames: Iterable[dict],
    engagement: ActiveEngagement,
    *,
    sidecar_path: str | None = None,
    now: float | None = None,
) -> OverwatchSummary:
    """Consume the sensor stream in ops mode for one engagement.

    Appends each telemetry record to ``data/engagements/<id>.overwatch.jsonl`` (or an
    override ``sidecar_path``) and returns an :class:`OverwatchSummary`. The sidecar's
    parent directory is created if missing.
    """
    path = sidecar_path or engagement.sidecar_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    summary = OverwatchSummary()
    with open(path, "a", encoding="utf-8") as sink:
        for record in stream(frames, engagement, now=now):
            sink.write(json.dumps(record, separators=(",", ":")) + "\n")
            summary.update(record)
    return summary
