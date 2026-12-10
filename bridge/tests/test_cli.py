"""CLI dispatch tests for commands that have different argument sets."""

import json

from heimdallr_ops.__main__ import main


def test_recon_dispatch_does_not_require_engagement_arguments(tmp_path, capsys):
    bssid = "02:00:00:62:3a:44"
    aps = tmp_path / "aps.json"
    clients = tmp_path / "clients.json"
    aps.write_text(json.dumps({bssid: {
        "ssid": "LabNet", "ch": 11, "sec": "WPA2", "pmf": 0,
        "rssi": -47, "last_seen": 1000,
    }}))
    clients.write_text(json.dumps({}))

    result = main(["recon", "--aps", str(aps), "--clients", str(clients)])

    assert result == 0
    output = capsys.readouterr().out
    assert "LabNet" in output
    assert bssid in output
    assert "last-observed" in output
