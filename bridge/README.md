# Ops-mode bridge

The ops-mode bridge reads the Heimdallr XIAO sensor on an Ulfberht Pi and reinterprets its
management-frame stream as **attack telemetry**, scoped to the active engagement — instead of as
threat findings the way the defensive-edition bridge does.

> **Status: scaffold.** The modules under `heimdallr_ops/` are stubs that fix the shape of the work.
> Nothing is implemented yet. See [../docs/OVERWATCH.md](../docs/OVERWATCH.md) for the design and the
> phased plan.

## Layout

```
heimdallr_ops/
  __init__.py     package + version
  edition.py      detect the Ulfberht edition (/etc/ragnar-edition, GET /api/edition)
  engagement.py   learn the active engagement's id / BSSID / channel; name the sidecar
  ops_mode.py     relabel + classify frames, write data/engagements/<id>.overwatch.jsonl
```

## What's intentionally not here

- **Firmware.** Unchanged from [Heimdallr (Blue)](https://github.com/babular-24365/heimdallr) — the
  sensor and its firmware are reused as-is, so there is no `firmware/` in this repo.
- **The sensor read path.** The plan is to reuse Blue's serial/stream handling rather than re-fork it;
  how that code is shared (vendored, imported, or submoduled) is an open decision, not yet made.

## Next step

Start with phase 2 in the design doc: edition detection plus the threat→telemetry relabel, proven on a
bench SSID. Phases 1–4 need no upstream Ragnar change.
