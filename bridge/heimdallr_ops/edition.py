"""Detect whether we are running on the Ulfberht (offensive) edition.

Ragnar gates the offensive edition behind a build-time marker and an API:

- marker file ``/etc/ragnar-edition`` (written only by the official image build;
  a manual Ragnar install on a stock Kali box reports ``edition=standard``)
- ``GET /api/edition``

Ops mode should only activate on Ulfberht. See docs/OVERWATCH.md §1, §4.2.

The marker file is read first (cheap, no network); the API is a fallback. If
neither can be read, we conservatively report ``"standard"`` so ops mode does
*not* activate on an unknown host.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

EDITION_MARKER = "/etc/ragnar-edition"
EDITION_API = "/api/edition"
DEFAULT_API_BASE = "http://127.0.0.1:8000"

#: Edition strings that mean "offensive edition, ops mode may activate".
OFFENSIVE_EDITIONS = frozenset({"ulfberht"})

_API_TIMEOUT = 2.0


def _parse_edition_text(text: str) -> str | None:
    """Pull an edition token out of marker-file or API text, tolerantly.

    Accepts a bare token (``ulfberht``), ``key=value`` lines
    (``edition=ulfberht``), or a JSON object (``{"edition": "ulfberht"}``).
    Returns the lower-cased edition, or ``None`` if nothing usable is found.
    """
    text = (text or "").strip()
    if not text:
        return None
    if text[:1] in "{[":
        try:
            obj = json.loads(text)
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            val = obj.get("edition") or obj.get("Edition")
            if val:
                return str(val).strip().lower()
    for line in text.splitlines():
        line = line.strip()
        if "=" in line:
            key, _, val = line.partition("=")
            if key.strip().lower() == "edition" and val.strip():
                return val.strip().lower()
    first = text.splitlines()[0].strip().lower()
    return first or None


def _read_marker(marker_path: str) -> str | None:
    try:
        with open(marker_path, "r", encoding="utf-8") as fh:
            return _parse_edition_text(fh.read())
    except OSError:
        return None


def _query_api(api_base: str) -> str | None:
    url = api_base.rstrip("/") + EDITION_API
    try:
        with urllib.request.urlopen(url, timeout=_API_TIMEOUT) as resp:  # noqa: S310 (localhost)
            body = resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return _parse_edition_text(body)


def detect_edition(
    marker_path: str = EDITION_MARKER,
    api_base: str = DEFAULT_API_BASE,
) -> str:
    """Return the Ragnar edition string, e.g. ``"ulfberht"`` or ``"standard"``.

    Reads the marker file first, falls back to ``GET /api/edition``, and
    defaults to ``"standard"`` when neither is available.
    """
    return _read_marker(marker_path) or _query_api(api_base) or "standard"


def is_ulfberht(
    marker_path: str = EDITION_MARKER,
    api_base: str = DEFAULT_API_BASE,
) -> bool:
    """True when running on the offensive edition, so ops mode may activate."""
    return detect_edition(marker_path, api_base) in OFFENSIVE_EDITIONS
