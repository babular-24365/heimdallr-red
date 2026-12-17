"""The current Ulfbehrt release patch must contain its runtime overlay files."""
import hashlib
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_latest_patch_contains_ulfberht_runtime_files_and_valid_checksum():
    catalog = json.loads((ROOT / "integration/ulfberht-ragnar-patch.json").read_text(encoding="utf-8"))
    latest = next(item for item in catalog["releases"] if item["version"] == catalog["latest"])
    patch_path = ROOT / latest["patch"]
    patch_bytes = patch_path.read_bytes()
    patch = patch_bytes.decode("utf-8")

    assert hashlib.sha256(patch_bytes).hexdigest() == latest["sha256"]
    files = set(re.findall(r"^diff --git a/(\S+) b/\S+$", patch, re.MULTILINE))
    assert {
        "heimdallr_ulfberht_view.py",
        "web/scripts/heimdallr_actions.js",
        "web/scripts/heimdallr_ulfberht.js",
    } <= files
    assert "import heimdallr_ulfberht_view" in patch
    assert "_installed_patch_version()" in patch
    assert "Bridge / firmware / Heimdallr Patch" in patch
    assert "redHeimdallrActionsShowSection" in patch
    assert "20261217-heimdallr-tabs-v3" in patch
    for section in ("recon", "intel", "actions", "settings"):
        assert f"onclick=\"redHeimdallrActionsShowSection('{section}')\"" in patch
