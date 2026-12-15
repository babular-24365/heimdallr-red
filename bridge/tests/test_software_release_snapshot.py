"""Release inspection must leave the installed checkout untouched."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fcntl")
pytest.importorskip("pwd")
from heimdallr_ops import software_update as update


REVISION = "a" * 40
PATCH_PATH = "integration/ulfberht-ragnar-0.2.0.patch"
PATCH = b"example patch bytes\n"


def test_remote_main_revision_ignores_ssh_diagnostics():
    output = "Warning: SSH diagnostic\n" + REVISION + "\trefs/heads/main\n"
    assert update._remote_main_revision(output) == REVISION
    assert update._remote_main_revision(REVISION + "\trefs/heads/other") == ""
    assert update._remote_main_revision("fatal: repository unavailable") == ""


def configure_release(monkeypatch, *, digest=None, fetch_error=False):
    catalog = {
        "schema": 1,
        "channel": "ulfberht-ragnar",
        "releases": [{
            "version": "0.2.0",
            "patch": PATCH_PATH,
            "sha256": digest or hashlib.sha256(PATCH).hexdigest(),
        }],
    }
    commands = []
    monkeypatch.setattr(update.ru, "_read_json", lambda _path: {"red_repo": "/checkout"})

    def git(repo, *args, **kwargs):
        assert repo == "/checkout"
        commands.append(args)
        if args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return 0, "main"
        if args == ("status", "--porcelain", "--untracked-files=no"):
            return 0, ""
        if args[:1] == ("ls-remote",):
            return 0, REVISION + "\trefs/heads/main"
        if args[:1] == ("fetch",):
            return (1, "offline") if fetch_error else (0, "")
        raise AssertionError(args)

    def blob(repo, revision, path):
        assert (repo, revision) == ("/checkout", REVISION)
        return json.dumps(catalog).encode() if path.endswith(".json") else PATCH

    monkeypatch.setattr(update, "_source_git", git)
    monkeypatch.setattr(update, "_git_blob", blob)
    return commands


def test_snapshot_reads_pinned_release_without_checkout_changes(monkeypatch):
    commands = configure_release(monkeypatch)
    with update.release_snapshot() as (root, revision):
        snapshot = Path(root)
        assert revision == REVISION
        assert (snapshot / PATCH_PATH).read_bytes() == PATCH
        assert (snapshot / "integration/ulfberht-ragnar-patch.json").is_file()
    assert not snapshot.exists()
    assert ("fetch", "--no-tags", "--no-write-fetch-head", "origin", REVISION) in commands
    assert not any(args[0] in {"pull", "merge", "reset", "checkout"} for args in commands)


def test_snapshot_rejects_bad_checksum(monkeypatch):
    configure_release(monkeypatch, digest="0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        with update.release_snapshot():
            pytest.fail("Invalid patch was accepted")


def test_snapshot_fails_closed_on_fetch_error(monkeypatch):
    configure_release(monkeypatch, fetch_error=True)
    with pytest.raises(ValueError, match="fetch"):
        with update.release_snapshot():
            pytest.fail("Failed fetch was accepted")


def test_snapshot_with_real_git_preserves_checkout(tmp_path, monkeypatch):
    remote, checkout, publisher = (tmp_path / name for name in ("remote.git", "checkout", "publisher"))

    def git(repo, *args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout

    subprocess.run(["git", "init", "--bare", str(remote)], capture_output=True, check=True)
    subprocess.run(["git", "clone", str(remote), str(publisher)], capture_output=True, check=True)
    git(publisher, "checkout", "-b", "main")
    git(publisher, "config", "user.name", "Test")
    git(publisher, "config", "user.email", "test@example.invalid")
    (publisher / "initial").write_text("initial")
    git(publisher, "add", ".")
    git(publisher, "commit", "-m", "initial")
    git(publisher, "push", "-u", "origin", "main")
    subprocess.run(["git", "clone", "--branch", "main", str(remote), str(checkout)],
                   capture_output=True, check=True)
    original = git(checkout, "rev-parse", "HEAD")
    integration = publisher / "integration"
    integration.mkdir()
    (publisher / PATCH_PATH).write_bytes(PATCH)
    catalog = {"schema": 1, "channel": "ulfberht-ragnar", "releases": [
        {"version": "0.2.0", "patch": PATCH_PATH, "sha256": hashlib.sha256(PATCH).hexdigest()}
    ]}
    (integration / "ulfberht-ragnar-patch.json").write_text(json.dumps(catalog))
    git(publisher, "add", ".")
    git(publisher, "commit", "-m", "release")
    git(publisher, "push", "origin", "main")
    monkeypatch.setattr(update.ru, "_read_json", lambda _path: {"red_repo": str(checkout)})

    def local_git(repo, *args, **kwargs):
        result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
        return result.returncode, (result.stdout + result.stderr).strip()

    monkeypatch.setattr(update, "_source_git", local_git)
    monkeypatch.setattr(update, "_git_blob", lambda repo, rev, path: git(repo, "show", rev + ":" + path))
    (checkout / "local-record").write_text("private")
    with update.release_snapshot() as (root, revision):
        assert revision == git(publisher, "rev-parse", "HEAD").decode().strip()
        assert (Path(root) / PATCH_PATH).read_bytes() == PATCH
    assert git(checkout, "rev-parse", "HEAD") == original
    assert not (checkout / "integration").exists()
    assert (checkout / "local-record").read_text() == "private"
