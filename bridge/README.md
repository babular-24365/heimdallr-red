# Ops-mode bridge

The ops-mode bridge reads the Heimdallr XIAO sensor on a Ragnar OS-Ulfbehrt Pi and reinterprets its
management-frame stream as **attack telemetry**, scoped to the active engagement — instead of as
threat findings the way the defensive-edition bridge does.

> **Status: phases 2–3 implemented** (v0.2.0). Edition detection, the threat→telemetry relabel +
> classification, the engagement scope/sidecar, the landed / PMF-held verdict, **and the Ragnar OS-Ulfbehrt-side
> consumer** (`reader` + CLI: drive the focus-request file, read the bridge's tagged `frames.jsonl` +
> findings into a verdict report) all work and are tested (`tests/`, 26 passing). Validated against the
> real Ragnar OS 0.20.0 log schema on Ragnar OS-Ulfbehrt hardware. The live panel (phase 4) and report section (phase 5) are
> still to come. See [../docs/OVERWATCH.md](../docs/OVERWATCH.md) for the design and the phased plan.

## Layout

```
heimdallr_ops/
  __init__.py     package + version
  edition.py      detect the Ulfberht edition (/etc/ragnar-edition, GET /api/edition)
  engagement.py   learn the active engagement's id / BSSID / channel; name the sidecar
  ops_mode.py     relabel + classify frames, write data/engagements/<id>.overwatch.jsonl
  recon.py        read-only view of Ragnar OS's learned APs and clients
```

## Passive recon

On the Ragnar OS-Ulfbehrt Pi, review what Ragnar OS has observed:

```bash
python3 -m heimdallr_ops recon
python3 -m heimdallr_ops recon --bssid 02:00:00:00:00:07
python3 -m heimdallr_ops recon --json
```

The command reads Ragnar OS's existing `aps.json` and `clients.json` snapshots. It does not trigger a scan,
modify the bridge, or start an engagement. Client entries are labeled as last observed; they do not
confirm current association. Use `--aps` and `--clients` to read alternate snapshot files.

## What's intentionally not here

- **Firmware.** Unchanged from [Heimdallr (Ragnar OS)](https://github.com/babular-24365/heimdallr) — the
  sensor and its firmware are reused as-is, so there is no `firmware/` in this repo.
- **The sensor read path.** The plan is to reuse Ragnar OS's serial/stream handling rather than re-fork it;
  how that code is shared (vendored, imported, or submoduled) is an open decision, not yet made.

## Quick start

```python
from heimdallr_ops.engagement import ActiveEngagement
from heimdallr_ops import ops_mode

eng = ActiveEngagement.from_params("eng-001", bssid="02:00:00:00:00:08", channel=44)
summary = ops_mode.run(sensor_frames, eng)   # writes data/engagements/eng-001.overwatch.jsonl
print(summary.verdict())                      # "landed" | "no-op" | "no-signal"
```

The verdict mirrors the purple-loop bench: deauth frames on the target **plus a client reaction** =
`landed`; frames but **no reaction** = `no-op` (PMF held); **no target frames** = `no-signal` (park the
sensor on `ops_mode.channel_pin(eng)` and retry — the hop-dilution lesson from the bench).

## Next step

Phase 4 — the live **Overwatch panel** on the ⚔ Engagements tab, reading `stream()` + the sidecar.
Then phase 5, the report section. Both still need no engine change beyond a UI patch; phase 6 (the
`command`-step validator) is the only one that touches the engine allowlist.
