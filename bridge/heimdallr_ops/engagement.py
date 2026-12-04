"""Learn the active engagement so overwatch telemetry can be scoped to it.

The Ulfberht Engagements engine writes finished runs to ``data/engagements/<id>.json``
and serves reports from ``GET /api/ulfberht/report/<id>``. A wireless run takes a
monitor interface plus optional ``{bssid}`` and ``{channel}``. Ops mode needs the
active run's id, BSSID and channel to tag observed frames as target / collateral /
reaction, and to name the sidecar ``data/engagements/<id>.overwatch.jsonl``.

OPEN QUESTION (docs/OVERWATCH.md §9): how the bridge learns the *active* run cleanly
— an engine endpoint, a file the run writes, or the newest ``data/engagements/*.json``.
This is not yet settled, so the loader below is a stub.

STATUS: stub. Not implemented.
"""

from __future__ import annotations

from dataclasses import dataclass

ENGAGEMENTS_DIR = "data/engagements"


@dataclass(frozen=True)
class ActiveEngagement:
    """The engagement an overwatch run is scoped to."""

    engagement_id: str
    bssid: str | None = None
    channel: int | None = None

    def sidecar_path(self, engagements_dir: str = ENGAGEMENTS_DIR) -> str:
        """Path of the per-run overwatch sidecar next to the engine's own JSON."""
        return f"{engagements_dir}/{self.engagement_id}.overwatch.jsonl"


def current_engagement(engagements_dir: str = ENGAGEMENTS_DIR) -> ActiveEngagement | None:
    """Return the engagement in progress, or None if no run is active.

    Not implemented — the discovery mechanism is an open question (see module docstring).
    """
    raise NotImplementedError("active-engagement lookup not settled; see docs/OVERWATCH.md §9")
