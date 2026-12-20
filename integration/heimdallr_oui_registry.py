"""Runtime lookup for Heimdallr Red's packaged IEEE registry snapshot."""

from __future__ import annotations

import gzip
import os
import re

SNAPSHOT_NAME = "heimdallr_red_oui_snapshot.bin.gz"
HEADER_LEN = 512
RECORD_LEN = 128
KEY_LEN = 11
_TABLE = None
_INFO = None
_MTIME_NS = None


def _load():
    global _TABLE, _INFO, _MTIME_NS
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), SNAPSHOT_NAME)
    try:
        mtime_ns = os.stat(path).st_mtime_ns
    except OSError:
        mtime_ns = None
    if _INFO is not None and mtime_ns == _MTIME_NS:
        return _TABLE, _INFO
    _INFO = {"available": False, "source": "IEEE Registration Authority (MA-L, MA-M, MA-S)"}
    _MTIME_NS = mtime_ns
    try:
        with open(path, "rb") as stream:
            raw = gzip.decompress(stream.read())
        header = raw[:HEADER_LEN].decode("ascii", "strict").strip()
        if not header.startswith("HEIMDALLR IEEE RA SNAPSHOT v1"):
            return None, _INFO
        fields = dict(re.findall(r"([a-z_]+)=([^ ]+)", header))
        count = int(fields["records"])
        if int(fields["rec"]) != RECORD_LEN or int(fields["key"]) != KEY_LEN:
            return None, _INFO
        if len(raw) != HEADER_LEN + count * RECORD_LEN:
            return None, _INFO
        _TABLE = raw
        _INFO = {
            "available": True,
            "source": "IEEE Registration Authority (MA-L, MA-M, MA-S)",
            "generated": fields.get("generated"),
            "records": count,
            "ma_l": int(fields["ma_l"]),
            "ma_m": int(fields["ma_m"]),
            "ma_s": int(fields["ma_s"]),
        }
    except (OSError, ValueError, KeyError, UnicodeError, gzip.BadGzipFile):
        _TABLE = None
    return _TABLE, _INFO


def _search(table, count, key):
    low, high = 0, count - 1
    while low <= high:
        middle = (low + high) // 2
        start = HEADER_LEN + middle * RECORD_LEN
        record = table[start:start + RECORD_LEN]
        record_key = record[:KEY_LEN]
        if record_key == key:
            return record[KEY_LEN:].decode("utf-8", "replace").strip() or None
        if record_key < key:
            low = middle + 1
        else:
            high = middle - 1
    return None


def vendor_map(bssids):
    """Return likely IEEE registrants, using longest-prefix matching for global BSSIDs."""
    result = {}
    candidates = set()
    for value in bssids:
        bssid = str(value or "").lower()
        if not re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", bssid):
            continue
        first_octet = int(bssid[:2], 16)
        if first_octet & 0x02:
            result[bssid] = {"manufacturer": None, "manufacturer_status": "locally_administered"}
        elif first_octet & 0x01:
            result[bssid] = {"manufacturer": None, "manufacturer_status": "unknown"}
        else:
            candidates.add(bssid)
    table, info = _load()
    if table is None:
        return result
    for bssid in candidates:
        address = bssid.replace(":", "")
        vendor = None
        matched_bits = None
        for bits in (36, 28, 24):
            prefix = address[:bits // 4]
            key = (prefix.ljust(9, "0") + f"{bits:02d}").encode("ascii")
            vendor = _search(table, info["records"], key)
            if vendor:
                matched_bits = bits
                break
        result[bssid] = {
            "manufacturer": vendor,
            "manufacturer_status": "matched" if vendor else "unknown",
            "manufacturer_prefix_bits": matched_bits,
        }
    return result


def metadata():
    return dict(_load()[1])
