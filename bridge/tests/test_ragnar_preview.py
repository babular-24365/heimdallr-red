"""The Ragnar card must remain usable after release-check refactors."""
from types import SimpleNamespace

import pytest

pytest.importorskip("fcntl")
from heimdallr_ops import ragnar_update, web_runner


def test_ragnar_preview_returns_readiness_without_refreshing_checkout(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ragnar_update, "preview", lambda: {"ok": False, "blockers": ["Already current"]})
    monkeypatch.setattr(web_runner, "_json_file", lambda _path: {
        "patch_channel": "ulfberht-ragnar",
        "patch_catalog_file": "/var/lib/heimdallr-red/ulfberht-ragnar-patch.json",
    })
    monkeypatch.setattr(web_runner.subprocess, "run",
                        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="active"))
    original_is_file = web_runner.Path.is_file
    monkeypatch.setattr(web_runner.Path, "is_file",
                        lambda path: path.name == "heimdallr-update.path"
                        or original_is_file(path))
    assert web_runner._ragnar_update_preview() == 0
    import json
    response = json.loads(capsys.readouterr().out)
    assert response["ok"] is True
    assert response["preview"]["blockers"] == ["Already current"]
