"""Relabel the sensor stream as attack telemetry and write the overwatch sidecar.

This is the bulk of the work (docs/OVERWATCH.md §4.2). In ops mode the bridge keeps
reading the XIAO exactly as on the defensive side, but:

  * relabels a frame from a known source as "my attack landed" rather than "I am
    under attack";
  * tags each observed frame by its relation to the active engagement's target;
  * appends a compact record to ``data/engagements/<id>.overwatch.jsonl`` and feeds
    the live Overwatch panel.

STATUS: stub. Not implemented.
"""

from __future__ import annotations

from enum import Enum

from .engagement import ActiveEngagement


class Relation(str, Enum):
    """How an observed frame relates to the active engagement's scope."""

    TARGET = "target"        # in-scope BSSID / the thing we are attacking
    REACTION = "reaction"    # a target client's response (drop, reconnect, roam)
    COLLATERAL = "collateral"  # another BSSID — bleed, surfaced as a safety signal


def classify(frame: dict, engagement: ActiveEngagement) -> Relation:
    """Classify one parsed management frame relative to the engagement.

    Not implemented. Intended to compare the frame's BSSID/addresses and channel
    against ``engagement.bssid`` / ``engagement.channel``.
    """
    raise NotImplementedError("frame classification not implemented; see docs/OVERWATCH.md §4.2")


def to_telemetry(frame: dict, engagement: ActiveEngagement) -> dict:
    """Turn a parsed sensor frame into an overwatch telemetry record.

    The record reuses Heimdallr's existing JSONL shape (sender, BSSID, reason code,
    RSSI, channel, sequence, PMF) and adds ``engagement_id``, ``relation`` and a
    ``role`` field. Not implemented.
    """
    raise NotImplementedError("telemetry mapping not implemented; see docs/OVERWATCH.md §4.2")


def run(engagement: ActiveEngagement) -> None:
    """Consume the sensor stream in ops mode for one engagement. Not implemented."""
    raise NotImplementedError("ops-mode loop not implemented; see docs/OVERWATCH.md §10")
