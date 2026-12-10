"""Temporary wireless interface setup for ``ops engage`` auto mode."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class InterfaceState:
    name: str
    kind: str
    was_up: bool
    channel: Optional[int]
    changed_type: bool


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, check=False, text=True, capture_output=True)


def list_interfaces(run: Callable[[list[str]], subprocess.CompletedProcess] = _run) -> list[dict]:
    result = run(["iw", "dev"])
    if result.returncode:
        raise RuntimeError((result.stderr or "iw dev failed").strip())
    interfaces = []
    current = None
    for line in result.stdout.splitlines():
        if re.match(r"\s*(?:phy#\d+|Unnamed/non-netdev interface)", line):
            current = None
            continue
        match = re.match(r"\s*Interface\s+(\S+)", line)
        if match:
            current = {"name": match.group(1), "type": "unknown"}
            interfaces.append(current)
        elif current is not None:
            match = re.match(r"\s*type\s+(\S+)", line)
            if match:
                current["type"] = match.group(1)
            match = re.match(r"\s*channel\s+(\d+)", line)
            if match:
                current["channel"] = int(match.group(1))
    return interfaces


def choose_adapter(interfaces: list[dict], *, input_fn: Callable[[str], str] = input,
                   out: Callable[..., None] = print) -> Optional[str]:
    interfaces = [item for item in interfaces if item.get("type") in ("managed", "monitor")]
    if not interfaces:
        out("error: no wireless interfaces found by `iw dev`")
        return None
    out("Select the wireless interface for this engagement:")
    for i, item in enumerate(interfaces, 1):
        out("  %d) %s  (%s%s)" % (i, item["name"], item.get("type", "unknown"),
                                  ", ch %s" % item["channel"] if item.get("channel") else ""))
    try:
        answer = input_fn("interface number (or q to cancel): ").strip().lower()
    except EOFError:
        answer = "q"
    if answer == "q":
        out("selection cancelled")
        return None
    if not answer.isdigit() or not 1 <= int(answer) <= len(interfaces):
        out("invalid interface selection")
        return None
    return interfaces[int(answer) - 1]["name"]


def _checked(argv: list[str], run: Callable[[list[str]], subprocess.CompletedProcess]) -> None:
    result = run(argv)
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError("%s failed%s" % (" ".join(argv), ": " + detail if detail else ""))


def prepare_monitor(name: str, channel: int, *, run=_run) -> InterfaceState:
    interfaces = list_interfaces(run)
    current = next((x for x in interfaces if x["name"] == name), None)
    if current is None:
        raise RuntimeError("wireless interface %r was not found" % name)
    link = run(["ip", "-o", "link", "show", "dev", name])
    if link.returncode:
        raise RuntimeError((link.stderr or "could not inspect interface state").strip())
    was_up = bool(re.search(r"<[^>]*\bUP\b[^>]*>", link.stdout))
    old_kind = current.get("type", "unknown")
    old_channel = current.get("channel")
    if old_kind not in ("managed", "monitor"):
        raise RuntimeError("interface %s is %s; only managed or monitor interfaces are supported"
                           % (name, old_kind))
    changed_type = old_kind != "monitor"
    state = InterfaceState(name, old_kind, was_up, old_channel, changed_type)
    try:
        if changed_type:
            if was_up:
                _checked(["ip", "link", "set", "dev", name, "down"], run)
            _checked(["iw", "dev", name, "set", "type", "monitor"], run)
        _checked(["ip", "link", "set", "dev", name, "up"], run)
        _checked(["iw", "dev", name, "set", "channel", str(channel)], run)
    except BaseException:
        restore_monitor(state, run=run)
        raise
    return state


def restore_monitor(state: InterfaceState, *, run=_run) -> None:
    """Restore the prior interface type, channel, and administrative state."""
    errors = []

    def attempt(argv: list[str]) -> None:
        try:
            _checked(argv, run)
        except Exception as exc:
            errors.append(str(exc))

    attempt(["ip", "link", "set", "dev", state.name, "down"])
    if state.changed_type:
        attempt(["iw", "dev", state.name, "set", "type", state.kind])
    if state.channel is not None:
        attempt(["iw", "dev", state.name, "set", "channel", str(state.channel)])
    if state.was_up:
        attempt(["ip", "link", "set", "dev", state.name, "up"])
    if errors:
        raise RuntimeError("could not fully restore %s: %s" % (state.name, "; ".join(errors)))
