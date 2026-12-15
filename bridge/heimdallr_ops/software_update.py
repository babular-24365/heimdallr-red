"""Ulfbehrt-aware Heimdallr Bridge and integration-patch updater.

The Bridge source checkout is shared upstream code. Its stock self-updater also
manages Ragnar OS's standard patch, so this worker updates the Bridge only and
uses the Ulfbehrt patch catalog for Ragnar's overlay.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from . import ragnar_update as ru

SOURCE_FILE = Path("/opt/heimdallr/source")
INSTALL_DIR = Path("/opt/heimdallr/bridge")
BACKUP_DIR = Path("/var/lib/heimdallr-red/rollback/bridge")
STATUS_FILE = Path("/var/lib/heimdallr-red/software-update-status.json")
UPDATES_FILE = Path("/var/lib/heimdallr/updates.json")
LOCK_FILE = ru.LOCK_FILE
VERSION_RE = re.compile(r'^__version__ = "([^"]+)"', re.MULTILINE)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def _write(state: dict[str, Any]) -> None:
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".software-update-", dir=str(STATUS_FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATUS_FILE)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def _step(state: dict[str, Any], key: str, status: str, message: str) -> None:
    state.setdefault("steps", {})[key] = {"state": status, "message": message, "at": round(time.time(), 3)}
    state["updated"] = round(time.time(), 3)
    _write(state)


def _run_as_checkout_owner(path: str, args: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        info = os.stat(path)
        account = pwd.getpwuid(info.st_uid)
    except (OSError, KeyError) as exc:
        return 127, str(exc)
    command = ["runuser", "-u", account.pw_name, "--", "env",
               "HOME=" + account.pw_dir, "GIT_TERMINAL_PROMPT=0",
               "GIT_SSH_COMMAND=ssh -o BatchMode=yes -o ConnectTimeout=15", *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, str(exc)
    return result.returncode, ((result.stdout or "") + (result.stderr or "")).strip()


def _source_git(source: str, *args: str, timeout: int = 30) -> tuple[int, str]:
    return _run_as_checkout_owner(source, ["git", "-c", "core.fileMode=false", "-C", source, *args], timeout)


def _remote_main_revision(output: str) -> str:
    """Extract the requested ref even when SSH also emits diagnostic lines."""
    for line in output.splitlines():
        fields = line.split()
        if len(fields) == 2 and ru.SHA_RE.fullmatch(fields[0]) and fields[1] == "refs/heads/main":
            return fields[0]
    return ""


def _git_blob(repo: str, revision: str, path: str) -> bytes:
    """Read exact Git blob bytes as the checkout owner, preserving patch checksums."""
    info = os.stat(repo)
    account = pwd.getpwuid(info.st_uid)
    command = ["runuser", "-u", account.pw_name, "--", "env",
               "HOME=" + account.pw_dir, "GIT_TERMINAL_PROMPT=0",
               "GIT_SSH_COMMAND=ssh -o BatchMode=yes -o ConnectTimeout=15",
               "git", "-C", repo, "show", revision + ":" + path]
    try:
        result = subprocess.run(command, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Could not read the reviewed Ulfbehrt release.") from exc
    if result.returncode:
        raise ValueError("A file is missing from the reviewed Ulfbehrt release.")
    return result.stdout


@contextlib.contextmanager
def release_snapshot():
    """Inspect origin/main without changing the working tree or its branch."""
    repo = ru._read_json(ru.CONFIG_FILE).get("red_repo")
    if not isinstance(repo, str) or not repo:
        raise ValueError("Ulfbehrt integration source path is not configured.")
    code, branch = _source_git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if code or branch != "main":
        raise ValueError("Ulfbehrt integration source must be on main.")
    code, changes = _source_git(repo, "status", "--porcelain", "--untracked-files=no")
    if code or changes:
        raise ValueError("Ulfbehrt integration source has tracked local changes; preserve or resolve them before checking releases.")
    code, remote = _source_git(repo, "ls-remote", "--exit-code", "origin", "refs/heads/main", timeout=30)
    revision = _remote_main_revision(remote) if not code else ""
    if not revision:
        detail = " Git access failed or timed out." if code else " Origin did not return refs/heads/main."
        raise ValueError("Could not locate the Ulfbehrt main release on origin." + detail)
    code, output = _source_git(repo, "fetch", "--no-tags", "--no-write-fetch-head", "origin", revision, timeout=45)
    if code:
        raise ValueError("Could not fetch Ulfbehrt release metadata. Check repository access and try again.")
    catalog_path = "integration/ulfberht-ragnar-patch.json"
    raw = _git_blob(repo, revision, catalog_path)
    try:
        catalog = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise ValueError("The fetched Ulfbehrt patch catalog is invalid.") from exc
    if not isinstance(catalog, dict) or catalog.get("schema") != 1 or catalog.get("channel") != "ulfberht-ragnar":
        raise ValueError("The fetched Ulfbehrt patch catalog has an unsupported format.")
    releases = catalog.get("releases")
    if not isinstance(releases, list) or not releases:
        raise ValueError("The fetched Ulfbehrt patch catalog contains no releases.")
    with tempfile.TemporaryDirectory(prefix="ulfberht-release-") as directory:
        root = Path(directory)
        target = root / catalog_path
        target.parent.mkdir(parents=True)
        target.write_bytes(raw)
        for row in releases:
            if not isinstance(row, dict):
                raise ValueError("Invalid Ulfbehrt patch catalog entry.")
            path, digest = row.get("patch"), row.get("sha256")
            if (not isinstance(path, str) or not re.fullmatch(r"integration/[A-Za-z0-9_.-]+[.]patch", path)
                    or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise ValueError("Invalid Ulfbehrt patch catalog entry.")
            blob = _git_blob(repo, revision, path)
            if hashlib.sha256(blob).hexdigest() != digest:
                raise ValueError("A fetched Ulfbehrt patch failed its catalog checksum.")
            (root / path).write_bytes(blob)
        yield str(root), revision


def _installed_bridge() -> str | None:
    try:
        source = (INSTALL_DIR / "heimdallr_bridge" / "__init__.py").read_text(encoding="utf-8")
    except OSError:
        return None
    match = VERSION_RE.search(source)
    return match.group(1) if match else None


def _installed_patch(red_repo: str, ragnar_dir: str, releases: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Identify the applied integration patch by its content, independent of Ragnar's HEAD."""
    matches = []
    for release in releases:
        if not SEMVER_RE.fullmatch(str(release.get("version", ""))):
            continue
        try:
            patch = ru._resolve_patch(red_repo, release)
        except (OSError, ValueError):
            continue
        code, _ = ru._git(ragnar_dir, "apply", "--reverse", "--check", str(patch))
        if code == 0:
            matches.append(release)
    return max(matches, key=lambda row: _version_tuple(str(row.get("version", "0.0.0")))) if matches else None


def _software_patch_manifest(red_repo: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Merge published software-patch releases into the device-local catalog.

    This is intentionally used only by the Heimdallr software updater. The
    separate Ragnar updater continues to use its existing catalog selection.
    """
    manifest, _by_sha, _latest = ru._release_manifest(red_repo)
    source_root = Path(red_repo).resolve()
    source = ru._read_json(source_root / "integration" / "ulfberht-ragnar-patch.json")
    releases = {str(row.get("version")): dict(row) for row in manifest.get("releases", [])
                if isinstance(row, dict) and SEMVER_RE.fullmatch(str(row.get("version", "")))}
    for row in source.get("releases", []):
        if not isinstance(row, dict):
            continue
        version = str(row.get("version", ""))
        if version in releases or not SEMVER_RE.fullmatch(version):
            continue
        candidate = dict(row, _catalog_root=str(source_root))
        try:
            ru._resolve_patch(red_repo, candidate)
        except (OSError, ValueError):
            continue
        releases[version] = candidate
    ordered = sorted(releases.values(), key=lambda row: _version_tuple(str(row["version"])))
    if not ordered:
        raise ValueError("The Ulfbehrt integration patch catalog contains no valid releases.")
    manifest = dict(manifest)
    manifest["releases"] = ordered
    manifest["latest"] = ordered[-1]["version"]
    return manifest, ordered[-1]


def preview(*, red_repo_override: str | None = None) -> dict[str, Any]:
    blockers: list[str] = []
    config = ru._read_json(ru.CONFIG_FILE)
    red_repo = red_repo_override or config.get("red_repo")
    ragnar_dir = config.get("ragnar_dir")
    updates = ru._read_json(UPDATES_FILE)
    latest = updates.get("latest") if isinstance(updates.get("latest"), dict) else {}
    checked = updates.get("checked")
    installed_bridge = _installed_bridge()
    latest_bridge = latest.get("bridge")
    installed_patch = target_patch = None
    ragnar_head = None
    source = ""
    if not isinstance(red_repo, str) or not isinstance(ragnar_dir, str):
        blockers.append("Ulfbehrt and Ragnar checkout paths are not configured.")
    if updates.get("ok") is not True or not isinstance(checked, (int, float)) or time.time() - checked > 86400:
        blockers.append("Run Check for Updates and wait for a fresh successful Heimdallr check.")
    if not isinstance(latest_bridge, str) or not SEMVER_RE.fullmatch(latest_bridge):
        blockers.append("The latest Bridge version is unavailable in the release check.")
    if not installed_bridge:
        blockers.append("Could not read the installed Heimdallr Bridge version.")
    try:
        source = SOURCE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        blockers.append("The Bridge install source path is unavailable.")
    if source:
        if not Path(source, ".git").is_dir():
            blockers.append("The Bridge source is not a Git checkout.")
        else:
            code, branch = _source_git(source, "rev-parse", "--abbrev-ref", "HEAD")
            if code or branch != "main":
                blockers.append("The Bridge source checkout must be on main.")
            code, changes = _source_git(source, "status", "--porcelain", "--untracked-files=no")
            if code or changes:
                blockers.append("The Bridge source has tracked local changes; preserve or resolve them before updating.")
            if not Path(source, "bridge", "install.sh").is_file():
                blockers.append("The Bridge source checkout is missing bridge/install.sh.")
    if isinstance(red_repo, str) and isinstance(ragnar_dir, str):
        try:
            manifest, latest_release = _software_patch_manifest(red_repo)
            code, head = ru._git(ragnar_dir, "rev-parse", "HEAD")
            ragnar_head = head if code == 0 and ru.SHA_RE.fullmatch(head) else None
            if not ragnar_head:
                blockers.append("Could not read the installed Ragnar revision.")
            else:
                installed_patch = _installed_patch(red_repo, ragnar_dir, manifest["releases"])
                if installed_patch is None:
                    blockers.append("Could not identify the installed Ulfbehrt integration patch from the catalogued patch files.")
                if not isinstance(latest_release.get("version"), str) or not SEMVER_RE.fullmatch(latest_release["version"]):
                    blockers.append("The Ulfbehrt integration patch catalog contains an invalid release version.")
                else:
                    target_patch = latest_release
                    patch_path = ru._resolve_patch(red_repo, latest_release)
                    if installed_patch is None or installed_patch.get("version") != latest_release.get("version"):
                        okay, detail = ru._temp_patch_check(ragnar_dir, ragnar_head, patch_path)
                        if not okay:
                            blockers.append("The latest Ulfbehrt integration patch does not apply to the installed Ragnar revision: " +
                                            (detail.splitlines()[-1] if detail else "Git check failed."))
                if installed_patch is not None:
                    current_path = ru._resolve_patch(red_repo, installed_patch)
                    code, _ = ru._git(ragnar_dir, "apply", "--reverse", "--check", str(current_path))
                    if code:
                        blockers.append("The installed Ulfbehrt integration patch does not reverse-check cleanly.")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            blockers.append(str(exc))
    want_bridge = bool(installed_bridge and latest_bridge and installed_bridge != latest_bridge)
    want_patch = bool(installed_patch and target_patch and installed_patch.get("version") != target_patch.get("version"))
    if installed_bridge and latest_bridge and _version_tuple(installed_bridge) > _version_tuple(latest_bridge):
        blockers.append("The installed Bridge is newer than the checked release; downgrades are blocked.")
        want_bridge = False
    if not want_bridge and not want_patch and not blockers:
        blockers.append("Heimdallr software and the Ulfbehrt integration patch are already current.")
    return {"ok": not blockers, "blockers": blockers, "source": source,
            "bridge_current": installed_bridge, "bridge_latest": latest_bridge,
            "patch_current": installed_patch.get("version") if installed_patch else None,
            "patch_latest": target_patch.get("version") if target_patch else None,
            "ragnar_commit": ragnar_head, "checked": checked,
            "want_bridge": want_bridge, "want_patch": want_patch}


def _wait_bridge() -> bool:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            result = subprocess.run(["systemctl", "is-active", "heimdallr-bridge"], capture_output=True,
                                    text=True, timeout=5)
            if result.returncode == 0 and (result.stdout or "").strip() == "active":
                time.sleep(5)
                check = subprocess.run(["systemctl", "is-active", "heimdallr-bridge"], capture_output=True,
                                       text=True, timeout=5)
                return check.returncode == 0 and (check.stdout or "").strip() == "active"
        except (OSError, subprocess.SubprocessError):
            pass
        time.sleep(2)
    return False


def _restart_ragnar_stable() -> bool:
    try:
        restarted = subprocess.run(["systemctl", "restart", "ragnar"], capture_output=True, text=True, timeout=180)
        if restarted.returncode:
            return False
    except (OSError, subprocess.SubprocessError):
        return False
    return ru._wait_active(timeout=120, steady=10)


def _refresh_integration_runner(red_repo: str, revision: str) -> None:
    """Update the host-side runner as part of the Heimdallr software action.

    Ragnar's patch updates its WebUI routes; this refreshes the separate,
    root-owned runner those routes invoke. Keep both on the same Red revision.
    """
    if not Path(red_repo, ".git").is_dir():
        raise ValueError("Ulfbehrt integration source is not a Git checkout.")
    code, branch = _run_as_checkout_owner(red_repo, ["git", "-C", red_repo, "rev-parse", "--abbrev-ref", "HEAD"])
    if code or branch.strip() != "main":
        raise ValueError("Ulfbehrt integration source must be on main for automatic updates.")
    code, changes = _run_as_checkout_owner(red_repo, ["git", "-C", red_repo, "status", "--porcelain", "--untracked-files=no"])
    if code or changes:
        raise ValueError("Ulfbehrt integration source has tracked local changes; preserve or resolve them before updating.")
    if not isinstance(revision, str) or not ru.SHA_RE.fullmatch(revision):
        raise ValueError("The reviewed Ulfbehrt release revision is invalid.")
    code, output = _source_git(red_repo, "fetch", "--no-tags", "origin", revision, timeout=45)
    if code:
        detail = "\n".join(output.splitlines()[-4:]) if output else "Git failed without diagnostic output."
        detail = re.sub(r"(https?://)[^/@\s]+@", r"\1[redacted]@", detail)
        raise ValueError("Could not fetch the Ulfbehrt integration update: " + detail)
    code, output = _source_git(red_repo, "merge", "--ff-only", revision, timeout=45)
    if code:
        raise ValueError("Could not fast-forward to the reviewed Ulfbehrt release.")
    code, head = _source_git(red_repo, "rev-parse", "HEAD")
    if code or head != revision:
        raise ValueError("The Ulfbehrt checkout does not match the reviewed release.")
    installer = Path(red_repo, "integration", "install_ulfberht_actions.py")
    if not installer.is_file():
        raise ValueError("Ulfbehrt integration installer is missing.")
    result = subprocess.run([sys.executable, str(installer), "--runner-only"],
                            capture_output=True, text=True, timeout=90)
    if result.returncode:
        detail = (result.stderr or result.stdout or "installer failed").splitlines()
        raise ValueError("Could not refresh the privileged Ulfbehrt runner: " + (detail[-1] if detail else "unknown error"))


def run_update(expected_bridge: str, expected_patch: str, request_at: float) -> None:
    queued = ru._read_json(STATUS_FILE)
    state: dict[str, Any] = {"what": "software", "request_at": request_at, "expected_bridge": expected_bridge,
                             "expected_patch": expected_patch, "worker_unit": queued.get("worker_unit"),
                             "state": "running", "steps": {}, "message": "Preparing Heimdallr software update."}
    _write(state)
    lock_fd = None
    bridge_backup = None
    old_source_commit = None
    old_patch_removed = False
    new_patch_applied = False
    bridge_changed = False
    ragnar_dir = None
    old_patch_path = new_patch_path = None
    plan: dict[str, Any] = {}
    try:
        if queued.get("state") not in {"queued", "running"} or queued.get("expected_patch") != expected_patch:
            raise ValueError("The reviewed Ulfbehrt integration release is no longer queued.")
        lock_fd = os.open(LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another Heimdallr action or update is running.") from exc
        config = ru._read_json(ru.CONFIG_FILE)
        red_repo = config.get("red_repo")
        if not isinstance(red_repo, str) or not red_repo:
            raise ValueError("Ulfbehrt integration source path is not configured.")
        _step(state, "integration", "running", "Refreshing the Ulfbehrt web runner from its reviewed main branch.")
        _refresh_integration_runner(red_repo, queued.get("release_revision"))
        _step(state, "integration", "ok", "Ulfbehrt web runner and shared Bridge patch-channel config are current.")
        plan = preview()
        if not plan.get("ok") or plan.get("bridge_latest") != expected_bridge or plan.get("patch_latest") != expected_patch:
            raise ValueError("Update readiness changed; run Check for Updates again. " + "; ".join(plan.get("blockers", [])))
        red_repo, ragnar_dir = config["red_repo"], config["ragnar_dir"]
        manifest, _latest_release = _software_patch_manifest(red_repo)
        old_release = _installed_patch(red_repo, ragnar_dir, manifest["releases"])
        new_release = next((item for item in manifest["releases"] if item.get("version") == expected_patch), None)
        if old_release is None or new_release is None:
            raise ValueError("Could not resolve the installed and reviewed Ulfbehrt integration patch versions.")
        old_patch_path = ru._resolve_patch(red_repo, old_release)
        new_patch_path = ru._resolve_patch(red_repo, new_release)
        source = plan["source"]
        if plan["want_bridge"]:
            code, commit = _source_git(source, "rev-parse", "HEAD")
            if code:
                raise ValueError("Could not record the Bridge source revision.")
            old_source_commit = commit
            _step(state, "fetch", "running", "Fetching the checked Heimdallr Bridge release.")
            code, output = _source_git(source, "pull", "--ff-only", "origin", "main", timeout=300)
            if code:
                raise ValueError("Bridge source update failed: " + (output.splitlines()[-1] if output else "Git failed."))
            bridge_file = Path(source, "bridge", "heimdallr_bridge", "__init__.py")
            match = VERSION_RE.search(bridge_file.read_text(encoding="utf-8"))
            if not match or match.group(1) != expected_bridge:
                raise ValueError("The fetched Bridge source does not match the checked release.")
            _step(state, "fetch", "ok", "Fetched the reviewed Bridge version.")
        else:
            _step(state, "fetch", "ok", "The installed Bridge is already current.")
        if plan["want_patch"]:
            okay, detail = ru._temp_patch_check(ragnar_dir, plan["ragnar_commit"], new_patch_path)
            if not okay:
                raise ValueError("The reviewed Ulfbehrt integration patch failed its compatibility check against the installed Ragnar revision: " +
                                 (detail.splitlines()[-1] if detail else "Git check failed."))
        if plan["want_bridge"]:
            _step(state, "bridge", "running", "Backing up the installed Bridge and running its reviewed installer.")
            bridge_backup = Path(str(BACKUP_DIR) + ".new")
            shutil.rmtree(bridge_backup, ignore_errors=True)
            bridge_backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(INSTALL_DIR, bridge_backup, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            bridge_changed = True
            result = subprocess.run(["bash", "install.sh"], cwd=str(Path(source) / "bridge"),
                                    capture_output=True, text=True, timeout=600)
            if result.returncode or not _wait_bridge():
                detail = (result.stderr or result.stdout or "service health check failed").splitlines()
                raise ValueError("Heimdallr Bridge installer failed or the service did not remain active: " +
                                 (detail[-1] if detail else "unknown installer error"))
            _step(state, "bridge", "ok", "Heimdallr Bridge installed and remained active.")
        else:
            _step(state, "bridge", "ok", "Bridge install skipped; no Bridge version change.")
        if plan["want_patch"]:
            _step(state, "patch", "running", "Replacing the catalogued Ulfbehrt integration patch.")
            code, _ = ru._git(ragnar_dir, "apply", "--reverse", "--check", str(old_patch_path))
            if code:
                raise ValueError("The installed Ulfbehrt patch no longer reverse-checks.")
            code, output = ru._git(ragnar_dir, "apply", "--reverse", str(old_patch_path))
            if code:
                raise ValueError("Could not remove the installed Ulfbehrt patch: " + output[-250:])
            old_patch_removed = True
            code, output = ru._git(ragnar_dir, "apply", "--check", str(new_patch_path))
            if code:
                raise ValueError("The new Ulfbehrt patch failed its final apply check: " + output[-250:])
            code, output = ru._git(ragnar_dir, "apply", str(new_patch_path))
            if code:
                raise ValueError("Could not apply the new Ulfbehrt patch: " + output[-250:])
            new_patch_applied = True
            okay, detail = ru._python_compile(ragnar_dir, new_patch_path)
            if not okay:
                raise ValueError("Patched Python did not compile: " + detail[-250:])
            _step(state, "patch", "ok", "Ulfbehrt patch applied and Python files compile.")
        else:
            _step(state, "patch", "ok", "Ulfbehrt patch is already current for this Ragnar revision.")
        if plan["want_patch"] or plan["want_bridge"]:
            _step(state, "restart", "running", "Restarting Ragnar and checking that it stays healthy.")
            if not _restart_ragnar_stable():
                raise ValueError("Ragnar did not remain healthy after the update.")
            _step(state, "restart", "ok", "Ragnar is active and stable.")
        state.update(state="done", message=f"Heimdallr updated: Bridge {expected_bridge}; Ulfbehrt patch {expected_patch}.",
                     finished=round(time.time()))
        _write(state)
    except Exception as exc:
        errors: list[str] = []
        if old_patch_removed and ragnar_dir and old_patch_path:
            if new_patch_applied and new_patch_path:
                code, output = ru._git(ragnar_dir, "apply", "--reverse", str(new_patch_path))
                if code:
                    errors.append("could not remove the new Ulfbehrt patch: " + output[-200:])
            code, output = ru._git(ragnar_dir, "apply", str(old_patch_path))
            if code:
                errors.append("could not restore the previous Ulfbehrt patch: " + output[-200:])
        if bridge_changed and bridge_backup and bridge_backup.exists():
            try:
                shutil.rmtree(INSTALL_DIR, ignore_errors=True)
                shutil.copytree(bridge_backup, INSTALL_DIR)
                restarted = subprocess.run(["systemctl", "restart", "heimdallr-bridge"],
                                           capture_output=True, text=True, timeout=120)
                if restarted.returncode or not _wait_bridge():
                    errors.append("the restored Heimdallr Bridge did not pass its health check")
            except (OSError, subprocess.SubprocessError) as rollback_error:
                errors.append("could not restore the previous Heimdallr Bridge: " + str(rollback_error))
        if old_source_commit and plan.get("source"):
            code, output = _source_git(plan["source"], "reset", "--keep", old_source_commit, timeout=120)
            if code:
                errors.append("could not restore the Bridge source revision: " + output[-200:])
        if ragnar_dir and (old_patch_removed or bridge_changed):
            try:
                restarted = subprocess.run(["systemctl", "restart", "ragnar"],
                                           capture_output=True, text=True, timeout=180)
                if restarted.returncode or not ru._wait_active(timeout=120, steady=10):
                    errors.append("Ragnar did not pass its health check after rollback")
            except (OSError, subprocess.SubprocessError) as rollback_error:
                errors.append("could not restart Ragnar after rollback: " + str(rollback_error))
        state.update(state="rolled_back" if not errors else "failed",
                     message=str(exc) + ((" Rollback needs attention: " + "; ".join(errors)) if errors else
                                         " Previous installed state restored."),
                     finished=round(time.time()))
        _write(state)
    finally:
        if lock_fd is not None:
            os.close(lock_fd)


def main() -> int:
    if (len(sys.argv) != 5 or sys.argv[1] != "--run" or not SEMVER_RE.fullmatch(sys.argv[2])
            or not SEMVER_RE.fullmatch(sys.argv[3])):
        return 2
    try:
        request_at = float(sys.argv[4])
    except ValueError:
        return 2
    run_update(sys.argv[2], sys.argv[3], request_at)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
