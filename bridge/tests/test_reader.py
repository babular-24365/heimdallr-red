"""Tests for the Red-side reader: the focus-request file and the verdict assembly.

Frame and finding lines use the real log shapes confirmed on Red (frames.jsonl `df`
lines; findings with `detector`/`bssid`/`ended`/`frames`). No hardware touched.
"""

import json

from heimdallr_ops import reader
from heimdallr_ops.engagement import ActiveEngagement

TARGET = "02:00:00:00:00:07"   # Example_NoPMF, ch 157 (5 GHz)
CH = 157
VICTIM = "02:00:00:00:00:01"


def _eng(bssid=TARGET, channel=CH, eid="eng-1"):
    return ActiveEngagement.from_params(eid, bssid=bssid, channel=channel)


def _write_jsonl(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def _df(bssid=TARGET, eid="eng-1", count=10, prot=False, ch=CH):
    # Real frames.jsonl df shape, tagged by the bridge while a focus request is active.
    return {"t": "df", "sub": "deauth", "src": bssid, "dst": VICTIM, "bssid": bssid,
            "reason": 7, "prot": prot, "rssi": -43, "ch": ch, "count": count,
            "ts": 1796824782.1, "engagement_id": eid, "overwatch": True}


# --- focus request file --------------------------------------------------

def test_request_focus_writes_valid_file(tmp_path):
    path = tmp_path / "focus-request.json"
    req = reader.request_focus(_eng(), secs=600, path=str(path))
    on_disk = json.loads(path.read_text())
    assert on_disk == req
    assert on_disk["engagement_id"] == "eng-1" and on_disk["channel"] == 157
    assert on_disk["secs"] == 600 and on_disk["bssid"] == TARGET


def test_request_focus_clamps_secs(tmp_path):
    path = tmp_path / "f.json"
    assert reader.request_focus(_eng(), secs=5, path=str(path))["secs"] == 10        # floor
    assert reader.request_focus(_eng(), secs=99999, path=str(path))["secs"] == 36000  # ceil


def test_request_focus_rejects_bad_channel(tmp_path):
    path = str(tmp_path / "f.json")
    for bad in (0, 20, 200):   # 20 is in the 15-31 gap
        try:
            reader.request_focus(_eng(channel=bad), path=path)
            assert False, "expected ValueError for channel %r" % bad
        except ValueError:
            pass


def test_request_focus_rejects_bad_id(tmp_path):
    try:
        reader.request_focus(_eng(eid="bad id with spaces"), path=str(tmp_path / "f.json"))
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_release_focus_writes_off(tmp_path):
    path = tmp_path / "focus-request.json"
    reader.release_focus(str(path))
    assert json.loads(path.read_text()) == {"off": True}


# --- scoping + findings scan ---------------------------------------------

def test_in_scope_by_tag_or_bssid():
    eng = _eng()
    assert reader.in_scope({"engagement_id": "eng-1"}, eng) is True          # tag
    assert reader.in_scope({"bssid": TARGET.upper()}, eng) is True           # bssid (case)
    assert reader.in_scope({"src": TARGET}, eng) is True                     # finding src
    assert reader.in_scope({"bssid": "02:00:00:00:00:0c"}, eng) is False     # other AP


def test_scan_findings_counts_harvest_and_summary():
    eng = _eng()
    findings = [
        {"detector": "handshake_harvest", "bssid": TARGET},
        {"detector": "deauth_flood", "bssid": TARGET},                       # live
        {"detector": "deauth_flood", "bssid": TARGET, "ended": True, "frames": 2158},
        {"detector": "handshake_harvest", "bssid": "02:00:00:00:00:0c"},     # out of scope
    ]
    scan = reader.scan_findings(findings, eng)
    assert scan["harvests"] == 1 and scan["floods"] == 1
    assert len(scan["flood_summaries"]) == 1 and scan["flood_summaries"][0]["frames"] == 2158


# --- assess (end to end over temp logs) ----------------------------------

def test_assess_landed(tmp_path):
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    _write_jsonl(frames, [_df(count=40), _df(count=15)])
    _write_jsonl(findings, [{"detector": "handshake_harvest", "bssid": TARGET}])
    report = reader.assess(_eng(), frames_path=str(frames), findings_path=str(findings),
                           sidecar_path=str(tmp_path / "sc.jsonl"))
    assert report["verdict"] == "landed"
    assert report["harvests"] == 1
    assert report["target_deauths_live"] == 55 and report["true_count"] == 55
    assert "note" not in report


def test_assess_no_op_wide_channel_carries_20mhz_note(tmp_path):
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    _write_jsonl(frames, [_df(count=110, prot=True)])
    _write_jsonl(findings, [{"detector": "deauth_flood", "bssid": TARGET,
                             "ended": True, "frames": 2158}])
    report = reader.assess(_eng(), frames_path=str(frames), findings_path=str(findings),
                           sidecar_path=str(tmp_path / "sc.jsonl"))
    assert report["verdict"] == "no-op"
    assert report["true_count"] == 2158            # authoritative summary beats live count
    assert "20 MHz" in report.get("note", "")


def test_assess_no_signal_when_logs_empty(tmp_path):
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    frames.write_text("")
    findings.write_text("")
    report = reader.assess(_eng(), frames_path=str(frames), findings_path=str(findings),
                           sidecar_path=str(tmp_path / "sc.jsonl"))
    assert report["verdict"] == "no-signal" and report["true_count"] == 0


def test_assess_ignores_records_before_engagement_window(tmp_path):
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    run_start = 1796824782.0
    old_frame = _df(count=100)
    old_frame["ts"] = run_start - 1
    fresh_frame = _df(count=15)
    stale_harvest = {"detector": "handshake_harvest", "bssid": TARGET,
                     "engagement_id": "eng-1", "ts": run_start - 1}
    fresh_flood = {"detector": "deauth_flood", "bssid": TARGET,
                   "ended": True, "frames": 15, "ts": run_start + 1}
    _write_jsonl(frames, [old_frame, fresh_frame])
    _write_jsonl(findings, [stale_harvest, fresh_flood])

    report = reader.assess(_eng(), frames_path=str(frames), findings_path=str(findings),
                           sidecar_path=str(tmp_path / "sc.jsonl"), since=run_start)

    assert report["verdict"] == "no-op"
    assert report["true_count"] == 15
    assert report["harvests"] == 0
    assert report["window_start"] == run_start


def test_assess_uses_bridge_receive_time_when_sensor_clock_lags(tmp_path):
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    run_start = 1796927015.5565758
    captured_during_run = _df(count=21)
    captured_during_run.update(ts=1796926958.942, rx_ts=1796927015.96)
    _write_jsonl(frames, [captured_during_run])
    findings.write_text("")

    report = reader.assess(_eng(), frames_path=str(frames), findings_path=str(findings),
                           sidecar_path=str(tmp_path / "sc.jsonl"), since=run_start)

    assert report["verdict"] == "no-op"
    assert report["true_count"] == 21
    assert report["target_deauths_live"] == 21


def test_scan_findings_ignores_delayed_summary_for_flood_before_window():
    run_start = 1796927015.5565758
    delayed_old_flood = {
        "detector": "deauth_flood", "bssid": TARGET, "ended": True, "frames": 320,
        "started": 1796926958.942, "ts": 1796927062.963,
    }

    scan = reader.scan_findings([delayed_old_flood], _eng(), since=run_start)

    assert scan["flood_summaries"] == []
    assert scan["floods"] == 0


def test_assess_2ghz_no_op_has_no_note(tmp_path):
    # On 2.4 GHz a no-reaction flood is a confident PMF-held (no 20 MHz caveat).
    frames = tmp_path / "frames.jsonl"
    findings = tmp_path / "findings.jsonl"
    _write_jsonl(frames, [_df(count=64, prot=True, ch=3)])
    findings.write_text("")
    report = reader.assess(_eng(channel=3), frames_path=str(frames), findings_path=str(findings),
                           sidecar_path=str(tmp_path / "sc.jsonl"))
    assert report["verdict"] == "no-op" and "note" not in report
