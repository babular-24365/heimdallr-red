"""Detect whether we are running on the Ulfberht (offensive) edition.

Ragnar gates the offensive edition behind a build-time marker and an API:

- marker file ``/etc/ragnar-edition`` (written only by the official image build;
  a manual Ragnar install on a stock Kali box reports ``edition=standard``)
- ``GET /api/edition``

Ops mode should only activate on Ulfberht. See docs/OVERWATCH.md §1, §4.2.

STATUS: stub. Not implemented.
"""

from __future__ import annotations

EDITION_MARKER = "/etc/ragnar-edition"
EDITION_API = "/api/edition"


def detect_edition(marker_path: str = EDITION_MARKER) -> str:
    """Return the Ragnar edition string, e.g. ``"ulfberht"`` or ``"standard"``.

    Not implemented. Intended to read the marker file first and fall back to
    ``GET /api/edition``.
    """
    raise NotImplementedError("edition detection not implemented; see docs/OVERWATCH.md §4.2")


def is_ulfberht(marker_path: str = EDITION_MARKER) -> bool:
    """True when running on the offensive edition, so ops mode may activate."""
    raise NotImplementedError("edition detection not implemented; see docs/OVERWATCH.md §4.2")
