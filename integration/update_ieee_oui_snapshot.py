"""Refresh Heimdallr Red's offline IEEE MA-L/MA-M/MA-S vendor snapshot."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "integration" / "data" / "heimdallr_oui_snapshot.bin.gz"
SOURCES = {
    "MA-L": "https://standards-oui.ieee.org/oui/oui.csv",
    "MA-M": "https://standards-oui.ieee.org/oui28/mam.csv",
    "MA-S": "https://standards-oui.ieee.org/oui36/oui36.csv",
}
EXPECTED_HEX = {"MA-L": 6, "MA-M": 7, "MA-S": 9}
HEADER_LEN = 512
RECORD_LEN = 128
NAME_LEN = RECORD_LEN - 11


def _fetch(registry: str, url: str) -> tuple[bytes, list[tuple[str, str]]]:
    request = urllib.request.Request(url, headers={"User-Agent": "Heimdallr-Red-OUI-refresh/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read()
    rows: list[tuple[str, str]] = []
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "strict")))
    if not {"Registry", "Assignment", "Organization Name"}.issubset(reader.fieldnames or ()):
        raise ValueError(f"{registry} CSV has an unexpected header")
    for row in reader:
        if row.get("Registry") != registry:
            raise ValueError(f"Unexpected registry value in {registry} CSV")
        prefix = (row.get("Assignment") or "").replace("-", "").strip().lower()
        name = (row.get("Organization Name") or "").strip()
        if len(prefix) != EXPECTED_HEX[registry] or any(char not in "0123456789abcdef" for char in prefix) or not name:
            raise ValueError(f"Invalid {registry} assignment row")
        if len(name.encode("utf-8")) > NAME_LEN:
            raise ValueError(f"Organization name exceeds snapshot field: {name!r}")
        rows.append((prefix, name))
    if not rows:
        raise ValueError(f"IEEE returned no {registry} assignments")
    return raw, rows


def build_snapshot() -> tuple[bytes, dict[str, int], dict[str, str]]:
    combined: dict[tuple[str, int], str] = {}
    counts: dict[str, int] = {}
    hashes: dict[str, str] = {}
    for registry, url in SOURCES.items():
        raw, rows = _fetch(registry, url)
        counts[registry] = len(rows)
        hashes[registry] = hashlib.sha256(raw).hexdigest()
        bits = EXPECTED_HEX[registry] * 4
        for prefix, name in rows:
            key = (prefix, bits)
            existing = combined.get(key)
            if existing and name not in existing.split(" / "):
                combined[key] = " / ".join(sorted([*existing.split(" / "), name], key=str.casefold))
            else:
                combined[key] = name

    generated = datetime.now(timezone.utc).date().isoformat()
    header = (
        f"HEIMDALLR IEEE RA SNAPSHOT v1 generated={generated} "
        f"ma_l={counts['MA-L']} ma_m={counts['MA-M']} ma_s={counts['MA-S']} "
        f"records={len(combined)} rec={RECORD_LEN} key=11 name={NAME_LEN} "
        f"sha_ma_l={hashes['MA-L']} sha_ma_m={hashes['MA-M']} sha_ma_s={hashes['MA-S']}"
    ).encode("ascii")
    if len(header) > HEADER_LEN:
        raise ValueError("Snapshot metadata exceeds the fixed header")

    records = bytearray()
    for (prefix, bits), name in sorted(combined.items(), key=lambda item: (item[0][0].ljust(9, "0"), item[0][1])):
        key = (prefix.ljust(9, "0") + f"{bits:02d}").encode("ascii")
        label = name.encode("utf-8")
        records.extend(key + label.ljust(NAME_LEN, b" "))
    raw_snapshot = header.ljust(HEADER_LEN, b" ") + bytes(records)
    return gzip.compress(raw_snapshot, compresslevel=9, mtime=0), counts, hashes


def main() -> int:
    try:
        compressed, counts, hashes = build_snapshot()
    except Exception as exc:
        print(f"error: could not refresh IEEE OUI snapshot: {exc}", file=sys.stderr)
        return 1
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(compressed)
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(compressed):,} bytes)")
    print("IEEE rows: " + ", ".join(f"{name} {counts[name]:,}" for name in SOURCES))
    print("Source CSV SHA-256: " + ", ".join(f"{name} {hashes[name]}" for name in SOURCES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
