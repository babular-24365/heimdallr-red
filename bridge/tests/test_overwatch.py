"""Tests for the ops-mode bridge (phases 2-3).

Run from the ``bridge/`` dir: ``python -m pytest -q`` (matches CI).
The synthetic frames use the REAL frames.jsonl ``df`` shape (``sub`` / ``ch`` /
``prot`` / ``count``), confirmed against the Blue bridge's serial_link + service.
No hardware or network is touched.
"""

import json

from heimdallr_ops import ops_mode
from heimdallr_ops.edition import detect_edition, is_ulfberht
from heimdallr_ops.engagement import ActiveEngagement, current_engagement
from heimdallr_ops.ops_mode import Relation

TARGET_BSSID = "02:00:00:a1:f8:8c"
TARGET_CH = 44
VICTIM = "02:00:00:32:d2:8c"


def _deauth(bssid=TARGET_BSSID, src=TARGET_BSSID, dst=VICTIM, prot=None, ch=TARGET_CH, count=None):
    # Shape of a real frames.jsonl `df` line: sub/ch/prot/count, not subtype/channel/pmf.
    f = {"sub": "deauth", "src": src, "dst": dst, "bssid": bssid,
         "reason": 7, "rssi": -45, "ch": ch, "prot": prot}
    if count is not None:
        f["count"] = count
    return f


def _reassoc(bssid=TARGET_BSSID, src=VICTIM):
    return {"sub": "assoc", "src": src, "dst": bssid, "bssid": bssid, "rssi": -42, "ch": TARGET_CH}


# --- edition -------------------------------------------------------------

def test_edition_marker_bare_token(tmp_path):
    marker = tmp_path / "ragnar-edition"
    marker.write_text("ulfberht\n")
    assert detect_edition(str(marker)) == "ulfberht"
    assert is_ulfberht(str(marker)) is True


def test_edition_marker_key_value(tmp_path):
    marker = tmp_path / "ragnar-edition"
    marker.write_text("edition=standard\n")
    assert detect_edition(str(marker)) == "standard"
    assert is_ulfberht(str(marker)) is False


def test_edition_defaults_standard_when_missing(tmp_path):
    missing = tmp_path / "nope"
    assert detect_edition(str(missing), api_base="http://127.0.0.1:0") == "standard"


# --- engagement ----------------------------------------------------------

def test_from_params_normalises_and_names_sidecar():
    eng = ActiveEngagement.from_params("eng-001", bssid="02:00:00:a1:f8:8c", channel="44")
    assert eng.bssid == TARGET_BSSID        # lower-cased
    assert eng.channel == 44                # coerced to int
    assert eng.sidecar_path("x").endswith("eng-001.overwatch.jsonl")


def test_current_engagement_prefers_active_pointer(tmp_path):
    (tmp_path / "active.json").write_text(json.dumps(
        {"id": "live", "bssid": TARGET_BSSID, "channel": 44}))
    (tmp_path / "old.json").write_text(json.dumps({"id": "old", "channel": 1}))
    eng = current_engagement(str(tmp_path))
    assert eng is not None and eng.engagement_id == "live" and eng.channel == 44


def test_current_engagement_finds_nested_params(tmp_path):
    (tmp_path / "run.json").write_text(json.dumps(
        {"id": "r1", "params": {"bssid": TARGET_BSSID, "channel": 157}}))
    eng = current_engagement(str(tmp_path))
    assert eng is not None and eng.bssid == TARGET_BSSID and eng.channel == 157


# --- classification + real-schema aliases --------------------------------

def test_classify_target_reaction_collateral():
    eng = ActiveEngagement.from_params("e", bssid=TARGET_BSSID, channel=TARGET_CH)
    assert ops_mode.classify(_deauth(), eng) is Relation.TARGET        # sub=deauth on target
    assert ops_mode.classify(_reassoc(), eng) is Relation.REACTION     # non-deauth on target
    assert ops_mode.classify(_deauth(bssid="aa:bb:cc:dd:ee:ff"), eng) is Relation.COLLATERAL


def test_telemetry_maps_real_schema():
    eng = ActiveEngagement.from_params("e", bssid=TARGET_BSSID, channel=TARGET_CH)
    rec = ops_mode.to_telemetry(_deauth(prot=True, count=40), eng, now=123.456)
    assert rec["engagement_id"] == "e"
    assert rec["relation"] == "target" and rec["role"] == "attack"
    assert rec["direction"] == "ap_to_client"   # src == bssid
    assert rec["subtype"] == "deauth"           # from `sub`
    assert rec["pmf"] is True                   # from `prot`
    assert rec["count"] == 40                   # carried through
    assert rec["reason"] == 7 and rec["channel"] == 44 and rec["in_scope"] is True
    assert rec["ts"] == 123.456


def test_count_defaults_to_one_when_absent():
    eng = ActiveEngagement.from_params("e", bssid=TARGET_BSSID, channel=TARGET_CH)
    assert ops_mode.to_telemetry(_deauth(), eng)["count"] == 1


def test_direction_broadcast():
    eng = ActiveEngagement.from_params("e", bssid=TARGET_BSSID, channel=TARGET_CH)
    rec = ops_mode.to_telemetry(_deauth(dst="ff:ff:ff:ff:ff:ff"), eng)
    assert rec["direction"] == "broadcast"


# --- run / verdict (the bench discriminator) -----------------------------

def test_run_landed_writes_sidecar(tmp_path):
    eng = ActiveEngagement.from_params("eng-landed", bssid=TARGET_BSSID, channel=TARGET_CH)
    sidecar = tmp_path / "eng-landed.overwatch.jsonl"
    frames = [_deauth(), _deauth(), _reassoc()]   # attack + client reconnect
    summary = ops_mode.run(frames, eng, sidecar_path=str(sidecar))
    assert summary.verdict() == "landed"
    assert summary.target_deauths == 2 and summary.target_records == 2 and summary.reactions == 1
    lines = sidecar.read_text().strip().splitlines()
    assert len(lines) == 3 and json.loads(lines[0])["relation"] == "target"


def test_run_no_op_when_pmf_holds(tmp_path):
    eng = ActiveEngagement.from_params("eng-noop", bssid=TARGET_BSSID, channel=TARGET_CH)
    sidecar = tmp_path / "eng-noop.overwatch.jsonl"
    frames = [_deauth(prot=True), _deauth(prot=True)]   # flood, no reaction
    summary = ops_mode.run(frames, eng, sidecar_path=str(sidecar))
    assert summary.verdict() == "no-op"
    assert summary.reactions == 0 and summary.reason_codes == {7: 2}


def test_run_sums_count_for_true_flood_size(tmp_path):
    # Two df lines standing for 40 + 15 deauths = 55 on air (the metric Blue's
    # live finding understates). target_records counts lines; target_deauths sums count.
    eng = ActiveEngagement.from_params("eng-flood", bssid=TARGET_BSSID, channel=TARGET_CH)
    sidecar = tmp_path / "eng-flood.overwatch.jsonl"
    summary = ops_mode.run([_deauth(count=40), _deauth(count=15)], eng, sidecar_path=str(sidecar))
    assert summary.target_records == 2 and summary.target_deauths == 55
    assert summary.reason_codes == {7: 55} and summary.verdict() == "no-op"


def test_run_no_signal_when_only_collateral(tmp_path):
    eng = ActiveEngagement.from_params("eng-quiet", bssid=TARGET_BSSID, channel=TARGET_CH)
    sidecar = tmp_path / "eng-quiet.overwatch.jsonl"
    summary = ops_mode.run([_deauth(bssid="aa:bb:cc:dd:ee:ff")], eng, sidecar_path=str(sidecar))
    assert summary.verdict() == "no-signal"
    assert summary.collateral_frames == 1 and summary.target_deauths == 0


def test_channel_pin_returns_engagement_channel():
    eng = ActiveEngagement.from_params("e", bssid=TARGET_BSSID, channel=157)
    assert ops_mode.channel_pin(eng) == 157
