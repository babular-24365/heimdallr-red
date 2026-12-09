"""Learn the active engagement so overwatch telemetry can be scoped to it.

The Ulfberht Engagements engine writes finished runs to ``data/engagements/<id>.json``
and serves reports from ``GET /api/ulfberht/report/<id>``. A wireless run takes a
monitor interface plus optional ``{bssid}`` and ``{channel}``. Ops mode needs the
active run's id, BSSID and channel to tag observed frames as target / collateral /
reaction, and to name the sidecar ``data/engagements/<id>.overwatch.jsonl``.

OPEN QUESTION (docs/OVERWATCH.md §9): how the bridge learns the *active* run cleanly.
Until the engine's run lifecycle is reviewed in source, two paths are offered:

1. **Explicit (recommended).** The operator already types the BSSID/channel into the
   wireless run form, so the caller can build the scope directly with
   :meth:`ActiveEngagement.from_params`. This is exact and needs nothing from the engine.
2. **Discovery (provisional).** :func:`current_engagement` looks for an optional
   ``active.json`` pointer a run may write, then falls back to the newest
   ``<id>.json`` in the engagements dir. The newest-file fallback can pick a *finished*
   run, so treat it as a convenience, not ground truth, until §9 is settled.
"""

from __future__ import annotations

import glob
import json
import os
from dataclasses import dataclass

ENGAGEMENTS_DIR = "data/engagements"

#: Optional pointer a run may drop to name the active engagement explicitly.
ACTIVE_POINTER = "active.json"

# Nested containers in the engine's run JSON that may hold bssid / channel.
_SEARCH_CONTAINERS = ("params", "target", "scope", "wireless", "run", "form")


def _norm_bssid(bssid: object) -> str | None:
    if bssid in (None, ""):
        return None
    return str(bssid).strip().lower() or None


def _as_channel(channel: object) -> int | None:
    if channel in (None, ""):
        return None
    try:
        return int(str(channel).strip())
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class ActiveEngagement:
    """The engagement an overwatch run is scoped to."""

    engagement_id: str
    bssid: str | None = None
    channel: int | None = None

    def sidecar_path(self, engagements_dir: str = ENGAGEMENTS_DIR) -> str:
        """Path of the per-run overwatch sidecar next to the engine's own JSON."""
        return os.path.join(engagements_dir, f"{self.engagement_id}.overwatch.jsonl")

    @classmethod
    def from_params(
        cls,
        engagement_id: str,
        bssid: object = None,
        channel: object = None,
    ) -> "ActiveEngagement":
        """Build a scope from known run-form values (the recommended path)."""
        return cls(
            engagement_id=str(engagement_id),
            bssid=_norm_bssid(bssid),
            channel=_as_channel(channel),
        )


def _find_key(data: dict, key: str) -> object:
    """Find ``key`` at the top level, in known sub-dicts, or in a step's params."""
    val = data.get(key)
    if val not in (None, ""):
        return val
    for container in _SEARCH_CONTAINERS:
        sub = data.get(container)
        if isinstance(sub, dict) and sub.get(key) not in (None, ""):
            return sub[key]
    steps = data.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict):
                params = step.get("params")
                if isinstance(params, dict) and params.get(key) not in (None, ""):
                    return params[key]
    return None


def _id_from_path(path: str) -> str:
    base = os.path.basename(path)
    for suffix in (".overwatch.jsonl", ".json"):
        if base.endswith(suffix):
            return base[: -len(suffix)]
    return base


def _load_engagement_json(path: str) -> ActiveEngagement | None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    eid = data.get("id") or data.get("engagement_id") or _id_from_path(path)
    return ActiveEngagement(
        engagement_id=str(eid),
        bssid=_norm_bssid(_find_key(data, "bssid")),
        channel=_as_channel(_find_key(data, "channel")),
    )


def current_engagement(engagements_dir: str = ENGAGEMENTS_DIR) -> ActiveEngagement | None:
    """Return the engagement in progress, or ``None`` if none can be found.

    Tries the explicit ``active.json`` pointer first, then the newest ``<id>.json``.
    The newest-file fallback is provisional (see module docstring / OVERWATCH.md §9);
    prefer :meth:`ActiveEngagement.from_params` when the caller knows the scope.
    """
    pointer = os.path.join(engagements_dir, ACTIVE_POINTER)
    engagement = _load_engagement_json(pointer)
    if engagement is not None:
        return engagement

    candidates = [
        path
        for path in glob.glob(os.path.join(engagements_dir, "*.json"))
        if os.path.basename(path) != ACTIVE_POINTER
    ]
    candidates.sort(key=os.path.getmtime, reverse=True)
    for path in candidates:
        engagement = _load_engagement_json(path)
        if engagement is not None:
            return engagement
    return None
