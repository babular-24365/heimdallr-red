"""CLI dispatch tests for commands that have different argument sets."""

import json

from heimdallr_ops import __main__ as cli
from heimdallr_ops.__main__ import main


def test_recon_dispatch_does_not_require_engagement_arguments(tmp_path, capsys):
    bssid = "02:00:00:00:00:07"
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


def test_engage_resolves_unique_ssid_to_bssid_and_channel(tmp_path, monkeypatch):
    bssid = "02:00:00:00:00:07"
    aps = tmp_path / "aps.json"
    aps.write_text(json.dumps({bssid: {"ssid": "LabNet", "ch": 157}}))
    captured = {}

    def fake_run(engagement, **kwargs):
        captured["engagement"] = engagement
        captured["kwargs"] = kwargs
        return {"status": "aborted"}

    monkeypatch.setattr(cli.engage, "run_engagement", fake_run)
    monkeypatch.setattr(cli.engage.wireless, "list_interfaces",
                        lambda: [{"name": "wlan1", "type": "managed"}])
    monkeypatch.setattr(cli.engage.wireless, "choose_adapter", lambda _items: "wlan1")
    result = main(["engage", "--id", "ssid-1", "--ssid", "LabNet", "--aps", str(aps),
                   "--client", "02:00:00:00:00:01", "--count", "10"])

    assert result == 1
    assert captured["engagement"].bssid == bssid
    assert captured["engagement"].channel == 157
    assert captured["kwargs"]["aps_path"] == str(aps)


def test_engage_prompts_when_ssid_matches_multiple_radios(tmp_path, monkeypatch, capsys):
    first = "02:00:00:00:00:06"
    second = "02:00:00:00:00:07"
    aps = tmp_path / "aps.json"
    aps.write_text(json.dumps({
        first: {"ssid": "LabNet", "ch": 8},
        second: {"ssid": "LabNet", "ch": 157},
    }))
    captured = {}

    def fake_run(engagement, **kwargs):
        captured["engagement"] = engagement
        return {"status": "aborted"}

    monkeypatch.setattr(cli.engage, "run_engagement", fake_run)
    monkeypatch.setattr(cli.engage.wireless, "list_interfaces",
                        lambda: [{"name": "wlan1", "type": "managed"}])
    monkeypatch.setattr(cli.engage.wireless, "choose_adapter", lambda _items: "wlan1")
    monkeypatch.setattr("builtins.input", lambda _prompt: "2")
    result = main(["engage", "--id", "ssid-2", "--ssid", "LabNet", "--aps", str(aps),
                   "--client", "02:00:00:00:00:01", "--count", "10"])

    assert result == 1
    assert captured["engagement"].bssid == second
    assert captured["engagement"].channel == 157
    assert "multiple AP radios" in capsys.readouterr().out
