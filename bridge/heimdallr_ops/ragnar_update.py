"""Ulfbehrt-aware, reversible Ragnar patch update worker for Ulfberht."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

CONFIG_FILE = Path("/etc/heimdallr-red/runner.json")
UPDATES_FILE = Path("/var/lib/heimdallr/updates.json")
STATUS_FILE = Path("/var/lib/heimdallr-red/ragnar-update-status.json")
LOCK_FILE = "/run/lock/ulfberht-heimdallr-action.lock"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
TERMINAL_STATES = {"done", "nothing", "failed", "refused", "rolled_back"}
POST_UPDATE_TIMEOUT_S = 25 * 60


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_status(value: dict[str, Any]) -> None:
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ragnar-update-", dir=str(STATUS_FILE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, separators=(",", ":"))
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


def _git(repo: str, *args: str, timeout: int = 30, env: dict[str, str] | None = None) -> tuple[int, str]:
    argv = ["git", "-c", "safe.directory=" + repo, "-c", "core.fileMode=false", "-C", repo, *args]
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, str(exc)
    return result.returncode, ((result.stdout or "") + (result.stderr or "")).strip()


def _release_manifest(red_repo: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    override = Path("/var/lib/heimdallr-red/ulfberht-ragnar-patch.json")
    source_root = Path(red_repo).resolve()
    source_manifest = _read_json(source_root / "integration" / "ulfberht-ragnar-patch.json")
    if override.is_file():
        path = override
        catalog_root = override.parent.resolve()
    else:
        path = Path(red_repo) / "integration" / "ulfberht-ragnar-patch.json"
        # Repository catalog paths include the integration/ prefix and are rooted at the repo.
        catalog_root = Path(red_repo).resolve()
    manifest = _read_json(path)
    if manifest.get("schema") != 1 or manifest.get("channel") != "ulfberht-ragnar":
        raise ValueError("Ulfbehrt Ragnar patch catalog is missing or has an unsupported format.")
    releases = manifest.get("releases")
    if not isinstance(releases, list) or not releases:
        raise ValueError("Ulfbehrt Ragnar patch catalog contains no releases.")
    source_by_version = {row.get("version"): row for row in source_manifest.get("releases", [])
                         if isinstance(row, dict)}
    resolved_releases = []
    for row in releases:
        if not isinstance(row, dict):
            continue
        item = dict(row, _catalog_root=str(catalog_root))
        relative = item.get("patch")
        patch_path = (catalog_root / relative).resolve() if isinstance(relative, str) and not Path(relative).is_absolute() else None
        valid = bool(patch_path and catalog_root in patch_path.parents and patch_path.is_file())
        if valid:
            try:
                valid = hashlib.sha256(patch_path.read_bytes()).hexdigest() == item.get("sha256")
            except OSError:
                valid = False
        if not valid and override.is_file():
            fallback = source_by_version.get(item.get("version"))
            if fallback and fallback.get("sha256") == item.get("sha256"):
                item["patch"] = fallback.get("patch")
                item["_catalog_root"] = str(source_root)
        resolved_releases.append(item)
    releases = [row for row in resolved_releases
                if re.fullmatch(r"\d+\.\d+\.\d+", str(row.get("version", "")))]
    # Keep the device-local snapshots, but also expose newer published
    # integration releases. Patch versioning is independent of the Ragnar
    # commit recorded as the patch's source base; target compatibility is
    # established by the apply preflight below.
    known_versions = {str(row.get("version")) for row in releases}
    for row in source_manifest.get("releases", []):
        if not isinstance(row, dict):
            continue
        version = str(row.get("version", ""))
        if version in known_versions or not re.fullmatch(r"\d+\.\d+\.\d+", version):
            continue
        candidate = dict(row, _catalog_root=str(source_root))
        try:
            _resolve_patch(red_repo, candidate)
        except (OSError, ValueError):
            continue
        releases.append(candidate)
        known_versions.add(version)
    if not releases:
        raise ValueError("Ulfbehrt Ragnar patch catalog contains no valid releases.")
    releases.sort(key=lambda row: tuple(int(part) for part in str(row.get("version", "0.0.0")).split(".")))
    manifest["releases"] = releases
    manifest["latest"] = releases[-1].get("version")
    by_sha = {row.get("ragnar_commit"): row for row in releases}
    latest = releases[-1]
    return manifest, by_sha, latest


def _installed_release(red_repo: str, ragnar_dir: str, releases: list[dict[str, Any]], head: str) -> dict[str, Any] | None:
    """Identify the applied patch by content, regardless of its recorded source base."""
    matches = []
    for release in releases:
        try:
            patch = _resolve_patch(red_repo, release)
        except (OSError, ValueError):
            continue
        code, _ = _git(ragnar_dir, "apply", "--reverse", "--check", str(patch))
        if code == 0:
            matches.append(release)
    return matches[-1] if matches else None


def _resolve_patch(red_repo: str, release: dict[str, Any]) -> Path:
    relative = release.get("patch")
    if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("Patch catalog contains an unsafe file path.")
    root = Path(str(release.get("_catalog_root") or red_repo)).resolve()
    path = (root / relative).resolve()
    if root not in path.parents or not path.is_file():
        raise ValueError("A Ulfbehrt Ragnar patch file is missing.")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != release.get("sha256"):
        raise ValueError("A Ulfbehrt Ragnar patch failed its catalog checksum.")
    return path


def _path_overlaps(path: str, targets: set[str]) -> bool:
    return any(path == target or path.startswith(target.rstrip("/") + "/")
               or target.startswith(path.rstrip("/") + "/") for target in targets)


def preview() -> dict[str, Any]:
    config = _read_json(CONFIG_FILE)
    red_repo, ragnar_dir = config.get("red_repo"), config.get("ragnar_dir")
    blockers: list[str] = []
    if not isinstance(red_repo, str) or not isinstance(ragnar_dir, str):
        return {"ok": False, "blockers": ["Ulfbehrt and Ragnar checkout paths are not configured."]}
    try:
        manifest, _by_sha, latest_release = _release_manifest(red_repo)
        updates = _read_json(UPDATES_FILE)
        upstream = updates.get("ragnar") if isinstance(updates.get("ragnar"), dict) else {}
        latest = upstream.get("latest")
        checked = updates.get("checked")
        if updates.get("ok") is not True or not isinstance(checked, (int, float)) or time.time() - checked > 86400:
            blockers.append("Run Check for Updates and wait for a fresh successful Heimdallr check.")
        if upstream.get("state") != "update" or not isinstance(latest, str) or not SHA_RE.fullmatch(latest):
            blockers.append("Heimdallr does not report a newer Ragnar revision to install.")
        if upstream.get("branch") != latest_release.get("branch", "main"):
            blockers.append("The available Ragnar update is on a branch without a Ulfbehrt patch release.")
        code, head = _git(ragnar_dir, "rev-parse", "HEAD")
        if code or not SHA_RE.fullmatch(head):
            blockers.append("Could not read the installed Ragnar revision.")
            head = ""
        if head and head == latest:
            blockers.append("The installed Ragnar revision is already the checked latest revision.")
        if upstream.get("branch"):
            code, branch = _git(ragnar_dir, "rev-parse", "--abbrev-ref", "HEAD")
            if code or branch != upstream.get("branch"):
                blockers.append("Installed Ragnar is not on the branch reported by Heimdallr.")
        current_release = _installed_release(red_repo, ragnar_dir, manifest["releases"], head)
        if current_release is None:
            blockers.append("The installed Ulfbehrt patch baseline is not in the patch catalog.")
        target_release = latest_release
        current_patch_path = None
        if current_release:
            current_patch_path = _resolve_patch(red_repo, current_release)
            code, out = _git(ragnar_dir, "apply", "--reverse", "--check", str(current_patch_path))
            if code:
                blockers.append("The installed Ulfbehrt patch does not reverse cleanly: " + (out.splitlines()[-1] if out else "Git check failed."))
        target_patch_path = None
        if target_release:
            target_patch_path = _resolve_patch(red_repo, target_release)
            if latest and SHA_RE.fullmatch(latest):
                okay, detail = _temp_patch_check(ragnar_dir, latest, target_patch_path)
                if not okay:
                    blockers.append("Latest Ulfbehrt patch " + str(target_release.get("version"))
                                    + " does not apply cleanly to the available Ragnar revision: "
                                    + (detail.splitlines()[-1] if detail else "Git check failed."))
        changed: set[str] = set()
        if head and latest and SHA_RE.fullmatch(latest):
            code, incoming = _git(ragnar_dir, "diff", "--name-only", head, latest)
            if code:
                blockers.append("Could not inspect files changed by the available Ragnar update: "
                                + (incoming.splitlines()[-1] if incoming else "Git failed."))
            else:
                changed = set(incoming.splitlines())
        patched_paths = {path.decode("utf-8") for path in re.findall(
            rb"^diff --git a/(\S+) b/", current_patch_path.read_bytes(), re.MULTILINE
        )} if current_patch_path else set()
        code, status = _git(ragnar_dir, "status", "--porcelain=v1", "--untracked-files=all")
        if code:
            blockers.append("Could not inspect local Ragnar changes.")
        else:
            staged_code, staged = _git(ragnar_dir, "diff", "--cached", "--name-only")
            if staged_code:
                blockers.append("Could not inspect staged Ragnar changes.")
            elif staged:
                blockers.append("Staged Ragnar changes must be unstaged before updating; this preserves their file contents.")
            for line in status.splitlines():
                if len(line) < 4:
                    continue
                local_path = line[3:].split(" -> ")[-1].strip().strip('"')
                if local_path and local_path not in patched_paths and _path_overlaps(local_path, changed):
                    blockers.append("Local change overlaps Ragnar update path: " + local_path)
        return {"ok": not blockers, "blockers": blockers, "current": head,
                "latest": latest, "branch": upstream.get("branch"),
                "current_patch": current_release.get("version") if current_release else None,
                "target_patch": target_release.get("version") if target_release else None,
                "upstream_changed_paths": sorted(changed),
                "checked": checked}
    except (OSError, ValueError, TypeError) as exc:
        blockers.append(str(exc))
        return {"ok": False, "blockers": blockers}


def _save_step(state: dict[str, Any], name: str, status: str, message: str) -> None:
    state.setdefault("steps", {})[name] = {"state": status, "message": message, "at": round(time.time(), 3)}
    state["updated"] = round(time.time(), 3)
    _write_status(state)


def _temp_patch_check(ragnar_dir: str, target: str, patch_path: Path) -> tuple[bool, str]:
    fd, index_path = tempfile.mkstemp(prefix="ulfberht-ragnar-index-")
    os.close(fd)
    try:
        env = dict(os.environ, GIT_INDEX_FILE=index_path)
        code, out = _git(ragnar_dir, "read-tree", target, env=env)
        if code:
            return False, out
        code, out = _git(ragnar_dir, "apply", "--cached", "--check", str(patch_path), env=env)
        return code == 0, out
    finally:
        try:
            os.unlink(index_path)
        except FileNotFoundError:
            pass


def _python_compile(ragnar_dir: str, patch_path: Path) -> tuple[bool, str]:
    text = patch_path.read_text(encoding="utf-8", errors="replace")
    files = sorted(set(re.findall(r"^\+\+\+ b/(\S+\.py)$", text, re.MULTILINE)))
    files = [str(Path(ragnar_dir) / item) for item in files if (Path(ragnar_dir) / item).is_file()]
    if not files:
        return True, ""
    source = "import sys\nfor p in sys.argv[1:]:\n compile(open(p, encoding='utf-8').read(), p, 'exec')"
    try:
        result = subprocess.run([sys.executable, "-c", source, *files], capture_output=True,
                                text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return result.returncode == 0, ((result.stdout or "") + (result.stderr or "")).strip()


def _service_active() -> tuple[bool, str]:
    try:
        proc = subprocess.run(["systemctl", "show", "ragnar", "-p", "ActiveState", "-p", "NRestarts"],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False, ""
    props = dict(line.split("=", 1) for line in (proc.stdout or "").splitlines() if "=" in line)
    return proc.returncode == 0 and props.get("ActiveState") == "active", props.get("NRestarts", "")


def _wait_active(timeout: int = 120, steady: int = 15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        active, restarts = _service_active()
        if active:
            time.sleep(steady)
            active2, restarts2 = _service_active()
            return active2 and restarts2 == restarts
        time.sleep(2)
    return False


def run_update(expected: str, request_at: float | None = None) -> None:
    queued = _read_json(STATUS_FILE)
    if not isinstance(request_at, (int, float)) or request_at != queued.get("request_at") or queued.get("expected_commit") != expected:
        request_at = round(time.time(), 3)
    state: dict[str, Any] = {"what": "ragnar", "request_at": request_at,
                             "expected_commit": expected,
                             "worker_unit": queued.get("worker_unit"),
                             "state": "running", "steps": {}, "message": "Preparing Ulfbehrt patch update."}
    _write_status(state)
    lock_fd = None
    old_patch = new_patch = None
    old_head = target = ragnar_dir = None
    removed_old = moved = applied_new = False
    try:
        if not SHA_RE.fullmatch(expected):
            raise ValueError("Invalid expected Ragnar revision.")
        lock_fd = os.open(LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another Heimdallr wireless action or Ragnar update is running.") from exc
        plan = preview()
        if not plan.get("ok") or plan.get("latest") != expected:
            raise ValueError("Update preflight refused: " + "; ".join(plan.get("blockers", [])))
        config = _read_json(CONFIG_FILE)
        red_repo, ragnar_dir = config["red_repo"], config["ragnar_dir"]
        manifest, _by_sha, _candidate = _release_manifest(red_repo)
        old_head = plan["current"]
        target = expected
        old_release = _installed_release(red_repo, ragnar_dir, manifest["releases"], old_head)
        new_release = next((row for row in manifest["releases"]
                            if row.get("version") == plan.get("target_patch")), None)
        if new_release is None:
            raise ValueError("Could not resolve the reviewed Ulfbehrt patch release.")
        if old_release is None:
            raise ValueError("Could not identify the installed Ulfbehrt patch version by its catalogued reverse-check.")
        old_patch, new_patch = _resolve_patch(red_repo, old_release), _resolve_patch(red_repo, new_release)

        _save_step(state, "fetch", "running", "Fetching the exact revision reported by Heimdallr.")
        branch = plan.get("branch") or "main"
        code, out = _git(ragnar_dir, "fetch", "--no-tags", "origin", branch, timeout=300)
        if code:
            raise ValueError("Could not fetch Ragnar upstream: " + (out.splitlines()[-1] if out else "Git failed."))
        code, fetched = _git(ragnar_dir, "rev-parse", "FETCH_HEAD")
        if code or fetched != target:
            raise ValueError("Ragnar upstream moved after the check; run Check for Updates again.")
        code, incoming = _git(ragnar_dir, "diff", "--name-only", old_head, target)
        actual_changed = set(incoming.splitlines()) if code == 0 else set()
        if code or actual_changed != set(plan.get("upstream_changed_paths", [])):
            raise ValueError("Ragnar's changed-file list differs from the reviewed update; run Check for Updates again.")
        okay, detail = _temp_patch_check(ragnar_dir, target, new_patch)
        if not okay:
            raise ValueError("Ulfbehrt patch no longer applies cleanly to the target: " + (detail.splitlines()[-1] if detail else "Git check failed."))
        _save_step(state, "fetch", "ok", "Fetched the checked Ragnar revision; Ulfbehrt patch compatibility preflight passed.")

        code, out = _git(ragnar_dir, "apply", "--reverse", "--check", str(old_patch))
        if code:
            raise ValueError("The installed Ulfbehrt patch no longer reverses cleanly; no update was started.")
        _save_step(state, "remove_old", "running", "Removing the recorded Ulfbehrt patch from the current Ragnar revision.")
        code, out = _git(ragnar_dir, "apply", "--reverse", str(old_patch))
        if code:
            raise ValueError("Could not remove the old Ulfbehrt patch: " + (out.splitlines()[-1] if out else "Git failed."))
        removed_old = True
        code, status = _git(ragnar_dir, "status", "--porcelain=v1", "--untracked-files=all")
        if code:
            raise ValueError("Could not verify Ragnar changes after removing the old Ulfbehrt patch.")
        remaining = []
        for line in status.splitlines():
            if len(line) < 4:
                continue
            local_path = line[3:].split(" -> ")[-1].strip().strip('"')
            if local_path and _path_overlaps(local_path, actual_changed):
                remaining.append(local_path)
        if remaining:
            raise ValueError("Local changes remain on upstream update paths after Ulfbehrt patch removal: " + ", ".join(sorted(set(remaining))))
        code, out = _git(ragnar_dir, "merge", "--ff-only", target, timeout=300)
        if code:
            raise ValueError("Ragnar did not fast-forward: " + (out.splitlines()[-1] if out else "Git failed."))
        moved = True
        _save_step(state, "apply_new", "running", "Applying the Ulfbehrt patch prepared for this Ragnar revision.")
        code, out = _git(ragnar_dir, "apply", "--check", str(new_patch))
        if code:
            raise ValueError("The Ulfbehrt patch failed its final apply check: " + (out.splitlines()[-1] if out else "Git failed."))
        code, out = _git(ragnar_dir, "apply", str(new_patch))
        if code:
            raise ValueError("Could not apply the new Ulfbehrt patch: " + (out.splitlines()[-1] if out else "Git failed."))
        applied_new = True
        okay, detail = _python_compile(ragnar_dir, new_patch)
        if not okay:
            raise ValueError("Patched Python did not compile: " + (detail.splitlines()[-1] if detail else "compile failed."))
        _save_step(state, "apply_new", "ok", "New Ulfbehrt patch applied and touched Python files compile.")

        post_update = Path(ragnar_dir) / "scripts" / "post_update.sh"
        warnings: list[str] = []
        if post_update.is_file():
            _save_step(state, "post_update", "running", "Running Ragnar post-update tasks before the service restart.")
            command = ["bash", str(post_update), "--repo", ragnar_dir, "--no-restart"]
            if "requirements.txt" in actual_changed:
                command.append("--deps")
            try:
                result = subprocess.run(command, cwd=ragnar_dir, capture_output=True, text=True,
                                        timeout=POST_UPDATE_TIMEOUT_S)
                post_code = result.returncode
                post_output = ((result.stdout or "") + (result.stderr or "")).strip()
            except (OSError, subprocess.SubprocessError) as exc:
                post_code, post_output = 127, str(exc)
            if post_code:
                detail = [line.strip() for line in post_output.splitlines() if line.strip()]
                warning = "Ragnar post_update.sh reported a problem" + (
                    ": " + detail[-1][-300:] if detail else ". See Ragnar's post_update.log.")
                warnings.append(warning)
                _save_step(state, "post_update", "warning", warning)
            else:
                _save_step(state, "post_update", "ok", "Ragnar post-update tasks completed.")
        else:
            _save_step(state, "post_update", "skipped", "This Ragnar revision has no scripts/post_update.sh.")

        _save_step(state, "restart", "running", "Restarting Ragnar and waiting for it to remain healthy.")
        try:
            restarted = subprocess.run(["systemctl", "restart", "ragnar"], capture_output=True,
                                       text=True, timeout=180)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Ragnar restart command failed: " + str(exc)) from exc
        if restarted.returncode or not _wait_active():
            raise ValueError("Ragnar did not stay active after the update; the previous revision and Ulfbehrt patch will be restored.")
        _save_step(state, "restart", "ok", "Ragnar is active and stable.")
        message = f"Ragnar updated to {target[:7]} with Ulfbehrt patch {new_release['version']}."
        if warnings:
            message += " " + " ".join(warnings)
        state.update(state="done", message=message,
                     finished=round(time.time()))
        _write_status(state)
    except Exception as exc:
        message = str(exc)
        if removed_old and ragnar_dir and old_head and old_patch:
            rollback_errors = []
            if applied_new and new_patch:
                code, out = _git(ragnar_dir, "apply", "--reverse", str(new_patch))
                if code:
                    rollback_errors.append("could not remove the new patch: " + out[-300:])
            if moved:
                code, out = _git(ragnar_dir, "reset", "--keep", old_head, timeout=120)
                if code:
                    rollback_errors.append("could not restore the old Ragnar revision: " + out[-300:])
            code, out = _git(ragnar_dir, "apply", "--check", str(old_patch))
            if code == 0:
                code, out = _git(ragnar_dir, "apply", str(old_patch))
            if code:
                rollback_errors.append("could not restore the old Ulfbehrt patch: " + out[-300:])
            try:
                subprocess.run(["systemctl", "restart", "ragnar"], capture_output=True, text=True, timeout=180)
            except (OSError, subprocess.SubprocessError) as restart_error:
                rollback_errors.append("could not restart Ragnar after rollback: " + str(restart_error))
            if rollback_errors:
                state.update(state="failed", message=message + " Rollback needs attention: " + "; ".join(rollback_errors))
            else:
                state.update(state="rolled_back", message=message + " The previous Ragnar revision and Ulfbehrt patch were restored.")
        else:
            state.update(state="refused", message=message)
        state["finished"] = round(time.time())
        _write_status(state)
    finally:
        if lock_fd is not None:
            os.close(lock_fd)


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] != "--run" or not SHA_RE.fullmatch(sys.argv[2]):
        return 2
    try:
        request_at = float(sys.argv[3])
    except ValueError:
        return 2
    run_update(sys.argv[2], request_at)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
