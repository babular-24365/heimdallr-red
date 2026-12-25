"""Start Fresh must preserve Bridge settings and report its acknowledgment."""
import json

import pytest

from heimdallr_ops import fresh


def test_fresh_start_preserves_bridge_config_and_writes_request(monkeypatch, tmp_path):
    config_path = tmp_path / "heimdallr.json"
    original = {
        "patch_channel": "ulfberht-ragnar",
        "own_ssids": ["Lab"],
        "focus_own_channels": True,
        "client_inventory": {"aa:bb:cc:dd:ee:ff": {"name": "old-site-device"}},
    }
    config_path.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr(fresh, "BRIDGE_CONFIG_FILE", config_path)
    monkeypatch.setattr(fresh.time, "time", lambda: 1234.5678)

    request_at = fresh.start({"op": "fresh-start", "confirmed": True})

    updated = json.loads(config_path.read_text(encoding="utf-8"))
    assert request_at == 1234.568
    assert updated == {
        **original,
        "client_inventory": {},
        "fresh_request": {"at": 1234.568},
    }


def test_fresh_start_requires_explicit_confirmation():
    with pytest.raises(ValueError, match="explicit Start Fresh confirmation"):
        fresh.start({"op": "fresh-start", "confirmed": False})


def test_fresh_status_returns_bridge_acknowledgment(monkeypatch, tmp_path, capsys):
    status_path = tmp_path / "status.json"
    status_path.write_text(json.dumps({
        "state": "connected",
        "last_fresh": {"at": 1234.568, "applied_at": 1235},
    }), encoding="utf-8")
    monkeypatch.setattr(fresh, "SENSOR_STATUS_FILE", status_path)

    assert fresh.status() == {
        "last_fresh": {"at": 1234.568, "applied_at": 1235},
        "sensor_connected": True,
    }
