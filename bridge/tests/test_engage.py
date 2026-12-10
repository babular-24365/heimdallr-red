"""Tests for the engagement orchestrator (`ops engage`).

The firing / confirm / dwell seams are injected, so the whole loop is exercised with
no hardware and nothing is actually transmitted. SSID resolution reads a temp aps.json
in the shape the Blue bridge writes. Targeting mirrors aireplay's -a (--bssid, the AP)
and -c (--client, one endpoint), with --broadcast for the whole network.
"""

import json

from heimdallr_ops import engage
from heimdallr_ops.engagement import ActiveEngagement

TARGET = "02:00:00:62:3a:44"   # Example_NoPMF, ch 157 (5 GHz) — the AP (aireplay -a)
CH = 157
CLIENT = "02:00:00:a1:4c:ea"   # one endpoint on it (aireplay -c)
SSID = "Example_NoPMF"
RUN_START = 1796824782.0


def _eng(bssid=TARGET, channel=CH, eid="eng-1"):
    return ActiveEngagement.from_params(eid, bssid=bssid, channel=channel)


def _write(path, obj):
    path.write_text(json.dumps(obj))


def _aps(tmp_path, shape="dict"):
    path = tmp_path / "aps.json"
    rec = {"ssid": SSID, "ch": CH, "pmf": 0}
    if shape == "dict":
        _write(path, {TARGET: rec})
    elif shape == "wrapped":
        _write(path, {"aps": {TARGET: rec}})
    elif shape == "list":
        _write(path, [dict(rec, bssid=TARGET)])
    return str(path)


def _df(eid="eng-1", count=40):
    return {"t": "df", "sub": "deauth", "src": TARGET, "dst": CLIENT, "bssid": TARGET,
            "reason": 7, "prot": False, "rssi": -43, "ch": CH, "count": count,
            "ts": 1796824782.1, "engagement_id": eid, "overwatch": True}


def _logs(tmp_path, landed=True):
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    frames.write_text("\n".join(json.dumps(r) for r in [_df(count=40), _df(count=15)]) + "\n")
    findings.write_text(json.dumps({"detector": "handshake_harvest", "bssid": TARGET,
                                    "ts": 1796824782.1}) + "\n"
                        if landed else "")
    return str(frames), str(findings)


# --- SSID resolution -----------------------------------------------------

def test_resolve_ssid_dict_wrapped_and_list(tmp_path):
    for shape in ("dict", "wrapped", "list"):
        assert engage.resolve_ssid(TARGET, _aps(tmp_path, shape)) == SSID


def test_resolve_ssid_is_case_insensitive(tmp_path):
    assert engage.resolve_ssid(TARGET.upper(), _aps(tmp_path)) == SSID


def test_resolve_ssid_unknown_or_hidden_or_missing(tmp_path):
    assert engage.resolve_ssid("aa:bb:cc:dd:ee:ff", _aps(tmp_path)) is None   # not learned
    hidden = tmp_path / "h.json"
    _write(hidden, {TARGET: {"ssid": "", "ch": CH}})
    assert engage.resolve_ssid(TARGET, str(hidden)) is None                   # hidden
    assert engage.resolve_ssid(TARGET, str(tmp_path / "nope.json")) is None   # missing file


# --- validation ----------------------------------------------------------

def test_validate_good_auto_directed():
    assert engage.validate(_eng(), CLIENT, mode="auto", count=10, iface="wlan1mon") == []


def test_validate_good_auto_broadcast():
    assert engage.validate(_eng(), None, mode="auto", count=10, iface="wlan1mon", broadcast=True) == []


def test_validate_playbook_needs_no_client():
    assert engage.validate(_eng(), None, mode="playbook", count=10, iface=None) == []


def test_validate_catches_bad_inputs():
    assert engage.validate(_eng(bssid=None), CLIENT, mode="auto", count=10, iface="w")
    assert engage.validate(_eng(channel=20), CLIENT, mode="auto", count=10, iface="w")
    assert engage.validate(_eng(eid="bad id"), CLIENT, mode="auto", count=10, iface="w")
    assert engage.validate(_eng(), engage.BROADCAST, mode="auto", count=10, iface="w")  # client is bcast addr
    assert engage.validate(_eng(), TARGET, mode="auto", count=10, iface="w")   # client == AP
    assert engage.validate(_eng(), None, mode="auto", count=10, iface="w")     # neither client nor broadcast
    assert engage.validate(_eng(), CLIENT, mode="auto", count=10, iface="w", broadcast=True)  # both
    assert engage.validate(_eng(), CLIENT, mode="auto", count=999, iface="w")  # over cap
    assert engage.validate(_eng(), CLIENT, mode="auto", count=10, iface="")    # no iface
    assert engage.validate(_eng(), CLIENT, mode="sideways", count=10, iface="w")  # bad mode


# --- confirmation text (the SSID guard) ----------------------------------

def test_confirmation_shows_ssid_and_client():
    text = engage.confirmation_text(_eng(), SSID, CLIENT, mode="auto", count=10, iface="wlan1mon")
    assert SSID in text and TARGET in text and CLIENT in text


def test_confirmation_flags_unknown_broadcast_and_continuous():
    text = engage.confirmation_text(_eng(), None, None, mode="auto", count=0, iface="wlan1mon",
                                    broadcast=True)
    assert "unknown" in text.lower() and "CONTINUOUS" in text and "BROADCAST" in text


# --- attack argv ---------------------------------------------------------

def test_aireplay_argv_directed_broadcast_and_continuous():
    assert engage.aireplay_argv(TARGET, CLIENT, 10, "wlan1mon") == [
        "aireplay-ng", "--deauth", "10", "-a", TARGET, "-c", CLIENT, "wlan1mon"]
    bcast = engage.aireplay_argv(TARGET, None, 10, "wlan1mon", broadcast=True)
    assert bcast == ["aireplay-ng", "--deauth", "10", "-a", TARGET, "wlan1mon"]   # no -c
    cont = engage.aireplay_argv(TARGET, CLIENT, 0, "wlan1mon", fire_secs=20)
    assert cont[:3] == ["timeout", "20", "aireplay-ng"] and cont[3:5] == ["--deauth", "0"]


# --- playbook / record ---------------------------------------------------

def test_build_playbook_is_wireless_wifite():
    pb = engage.build_playbook(_eng())
    assert pb["wireless"] is True and pb["id"] == "eng-1"
    assert pb["steps"][0]["params"]["tool"] == "wifite"


def test_engagement_record_fields():
    rep = {"verdict": "landed", "true_count": 55, "harvests": 1}
    rec = engage.engagement_record(_eng(), rep, mode="auto", ssid=SSID, client=CLIENT,
                                   broadcast=False, count=10, fired=True, clock=lambda: 123.0)
    assert rec["ts"] == 123.0 and rec["verdict"] == "landed" and rec["fired"] is True
    assert rec["target_ssid"] == SSID and rec["client"] == CLIENT and rec["broadcast"] is False
    assert rec["report"] is rep


# --- orchestration (seams injected) --------------------------------------

def test_run_invalid_fires_nothing(tmp_path):
    focus = str(tmp_path / "focus.json")
    calls = []
    res = engage.run_engagement(_eng(bssid=None), CLIENT, mode="auto", focus_path=focus,
                                fire=lambda a: calls.append(a) or 0, sleep=lambda s: None,
                                out=lambda *a: None)
    assert res["status"] == "invalid" and calls == []
    assert not (tmp_path / "focus.json").exists()


def test_run_rejects_reused_engagement_id_before_firing(tmp_path):
    record_dir = tmp_path / "rec"
    record_dir.mkdir()
    (record_dir / "eng-1.json").write_text("{}")
    focus = str(tmp_path / "focus.json")
    calls = []

    res = engage.run_engagement(
        _eng(), CLIENT, mode="auto", focus_path=focus, record_dir=str(record_dir),
        fire=lambda argv: calls.append(argv) or 0, out=lambda *_args: None)

    assert res["status"] == "invalid"
    assert "new --id" in res["errors"][0]
    assert calls == []
    assert not (tmp_path / "focus.json").exists()


def test_run_aborted_fires_nothing(tmp_path):
    focus = str(tmp_path / "focus.json")
    calls = []
    res = engage.run_engagement(_eng(), CLIENT, mode="auto", aps_path=_aps(tmp_path),
                                focus_path=focus, confirm=lambda _p: False,
                                fire=lambda a: calls.append(a) or 0, sleep=lambda s: None,
                                out=lambda *a: None)
    assert res["status"] == "aborted" and calls == []
    assert not (tmp_path / "focus.json").exists()   # never pinned


def test_run_auto_directed_pins_fires_assesses_records(tmp_path):
    frames, findings = _logs(tmp_path, landed=True)
    focus = str(tmp_path / "focus.json")
    seen_focus = {}
    calls = []

    def fire(argv):
        calls.append(argv)
        seen_focus["during"] = json.loads((tmp_path / "focus.json").read_text())  # pinned now?
        return 0

    res = engage.run_engagement(
        _eng(), CLIENT, mode="auto", count=10, iface="wlan1mon", assume_yes=True,
        aps_path=_aps(tmp_path), focus_path=focus, frames_path=frames, findings_path=findings,
        record_dir=str(tmp_path / "rec"), fire=fire, sleep=lambda s: None,
        clock=lambda: RUN_START, out=lambda *a: None)

    assert res["status"] == "done" and res["report"]["verdict"] == "landed"
    assert calls == [["aireplay-ng", "--deauth", "10", "-a", TARGET, "-c", CLIENT, "wlan1mon"]]
    assert seen_focus["during"]["engagement_id"] == "eng-1"          # pinned while firing
    assert json.loads((tmp_path / "focus.json").read_text()) == {"off": True}  # released after
    saved = json.loads((tmp_path / "rec" / "eng-1.json").read_text())
    assert saved["verdict"] == "landed" and saved["client"] == CLIENT and saved["broadcast"] is False


def test_run_auto_fire_failure_skips_dwell_and_assessment(tmp_path, monkeypatch):
    focus = str(tmp_path / "focus.json")
    sleeps = []

    def unexpected_assess(*_args, **_kwargs):
        raise AssertionError("assessment must not run when the attack command failed")

    monkeypatch.setattr(engage.reader, "assess", unexpected_assess)
    res = engage.run_engagement(
        _eng(), CLIENT, mode="auto", assume_yes=True, aps_path=_aps(tmp_path),
        focus_path=focus, record_dir=str(tmp_path / "rec"), fire=lambda _argv: 1,
        sleep=sleeps.append, out=lambda *_args: None)

    assert res["status"] == "fire-failed"
    assert res["report"]["verdict"] == "fire-error"
    assert res["report"]["fire_returncode"] == 1
    assert sleeps == []
    assert json.loads((tmp_path / "focus.json").read_text()) == {"off": True}
    saved = json.loads((tmp_path / "rec" / "eng-1.json").read_text())
    assert saved["fired"] is False and saved["verdict"] == "fire-error"


def test_run_auto_broadcast_fires_without_client(tmp_path):
    frames, findings = _logs(tmp_path, landed=False)
    focus = str(tmp_path / "focus.json")
    calls = []
    res = engage.run_engagement(
        _eng(), None, mode="auto", broadcast=True, count=10, iface="wlan1mon", assume_yes=True,
        aps_path=_aps(tmp_path), focus_path=focus, frames_path=frames, findings_path=findings,
        record_dir=str(tmp_path / "rec"), fire=lambda a: calls.append(a) or 0,
        sleep=lambda s: None, out=lambda *a: None)
    assert res["status"] == "done"
    assert calls == [["aireplay-ng", "--deauth", "10", "-a", TARGET, "wlan1mon"]]   # no -c
    saved = json.loads((tmp_path / "rec" / "eng-1.json").read_text())
    assert saved["broadcast"] is True and saved["client"] is None


def test_run_manual_waits_then_assesses(tmp_path):
    frames, findings = _logs(tmp_path, landed=True)
    focus = str(tmp_path / "focus.json")
    waited = []
    res = engage.run_engagement(
        _eng(), CLIENT, mode="manual", assume_yes=True, aps_path=_aps(tmp_path), focus_path=focus,
        frames_path=frames, findings_path=findings, record_dir=str(tmp_path / "rec"),
        prompt_fire=lambda *a: waited.append(a), sleep=lambda s: None,
        clock=lambda: RUN_START, out=lambda *a: None)
    assert res["status"] == "done" and len(waited) == 1
    assert json.loads((tmp_path / "focus.json").read_text()) == {"off": True}


def test_run_playbook_writes_file_fires_nothing(tmp_path):
    focus = str(tmp_path / "focus.json")
    out = str(tmp_path / "pb.json")
    calls = []
    res = engage.run_engagement(_eng(), None, mode="playbook", aps_path=_aps(tmp_path),
                                focus_path=focus, playbook_out=out,
                                fire=lambda a: calls.append(a) or 0, out=lambda *a: None)
    assert res["status"] == "playbook" and calls == []
    assert not (tmp_path / "focus.json").exists()
    pb = json.loads((tmp_path / "pb.json").read_text())
    assert pb["wireless"] is True and pb["steps"][0]["params"]["tool"] == "wifite"
