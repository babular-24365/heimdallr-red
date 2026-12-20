"""Refresh the Red-owned IEEE MA-L/MA-M/MA-S snapshot in Ragnar's tree."""

from __future__ import annotations

import concurrent.futures
import csv
import fcntl
import gzip
import hashlib
import io
import os
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SOURCES = {
    "MA-L": "https://standards-oui.ieee.org/oui/oui.csv",
    "MA-M": "https://standards-oui.ieee.org/oui28/mam.csv",
    "MA-S": "https://standards-oui.ieee.org/oui36/oui36.csv",
}
HEX_LENGTH = {"MA-L": 6, "MA-M": 7, "MA-S": 9}
HEADER_LEN = 512
RECORD_LEN = 128
NAME_LEN = RECORD_LEN - 11
MAX_CSV_BYTES = 16 * 1024 * 1024
LOCK_FILE = "/run/lock/heimdallr-red-oui-refresh.lock"


def _fetch(registry: str, url: str) -> tuple[bytes, list[tuple[str, str]]]:
    request = urllib.request.Request(url, headers={"User-Agent": "Heimdallr-Red-OUI-refresh/1.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        raw = response.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise ValueError(f"IEEE {registry} file exceeded the size limit")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "strict")))
    if not {"Registry", "Assignment", "Organization Name"}.issubset(reader.fieldnames or ()):
        raise ValueError(f"IEEE {registry} CSV has an unexpected header")
    rows = []
    for row in reader:
        prefix = (row.get("Assignment") or "").replace("-", "").strip().lower()
        name = (row.get("Organization Name") or "").strip()
        if row.get("Registry") != registry:
            raise ValueError(f"IEEE {registry} CSV contains a different registry")
        if (len(prefix) != HEX_LENGTH[registry] or
                any(char not in "0123456789abcdef" for char in prefix) or not name):
            raise ValueError(f"IEEE {registry} CSV contains an invalid assignment")
        if len(name.encode("utf-8")) > NAME_LEN:
            raise ValueError(f"IEEE organization name exceeds the snapshot field: {name!r}")
        rows.append((prefix, name))
    if not rows:
        raise ValueError(f"IEEE returned no assignments for {registry}")
    return raw, rows


def _snapshot() -> tuple[bytes, dict]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {registry: pool.submit(_fetch, registry, url) for registry, url in SOURCES.items()}
        fetched = {registry: future.result() for registry, future in futures.items()}
    merged: dict[tuple[str, int], str] = {}
    counts, hashes = {}, {}
    for registry, (raw, rows) in fetched.items():
        counts[registry] = len(rows)
        hashes[registry] = hashlib.sha256(raw).hexdigest()
        bits = HEX_LENGTH[registry] * 4
        for prefix, name in rows:
            key = (prefix, bits)
            old = merged.get(key)
            if old and name not in old.split(" / "):
                merged[key] = " / ".join(sorted([*old.split(" / "), name], key=str.casefold))
            else:
                merged[key] = name
    generated = datetime.now(timezone.utc).date().isoformat()
    header = (f"HEIMDALLR IEEE RA SNAPSHOT v1 generated={generated} "
              f"ma_l={counts['MA-L']} ma_m={counts['MA-M']} ma_s={counts['MA-S']} "
              f"records={len(merged)} rec={RECORD_LEN} key=11 name={NAME_LEN} "
              f"sha_ma_l={hashes['MA-L']} sha_ma_m={hashes['MA-M']} sha_ma_s={hashes['MA-S']}").encode("ascii")
    if len(header) > HEADER_LEN:
        raise ValueError("IEEE snapshot metadata exceeds the header")
    records = bytearray()
    for (prefix, bits), name in sorted(merged.items(), key=lambda item: (item[0][0].ljust(9, "0"), item[0][1])):
        records.extend((prefix.ljust(9, "0") + f"{bits:02d}").encode("ascii"))
        records.extend(name.encode("utf-8").ljust(NAME_LEN, b" "))
    raw = header.ljust(HEADER_LEN, b" ") + records
    return gzip.compress(raw, compresslevel=9, mtime=0), {
        "generated": generated, "records": len(merged), "counts": counts, "source_sha256": hashes,
    }


def refresh(path: Path) -> dict:
    """Download, validate, and atomically replace one installed snapshot."""
    path = Path(path)
    if not path.is_absolute() or not path.parent.is_dir():
        raise ValueError("the configured Ragnar directory is unavailable")
    lock_fd = os.open(LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        os.close(lock_fd)
        raise ValueError("an IEEE manufacturer-list refresh is already running") from exc
    try:
        compressed, info = _snapshot()
        info["changed"] = not path.is_file() or hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(compressed).digest()
        if info["changed"]:
            fd, temporary = tempfile.mkstemp(prefix=".heimdallr-oui-", dir=str(path.parent))
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(compressed)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.chmod(temporary, 0o644)
                os.replace(temporary, path)
                directory_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            finally:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
        return info
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)
