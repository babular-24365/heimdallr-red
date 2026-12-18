# Ops-mode bridge

The ops-mode bridge reads the Heimdallr XIAO sensor on a Ragnar OS-Ulfbehrt Pi and reinterprets its
management-frame stream as **attack telemetry**, scoped to the active engagement — instead of as
threat findings the way the defensive-edition bridge does.

> **Status: bridge and WebUI integration implemented.** Edition detection, the threat→telemetry relabel +
> classification, the engagement scope/sidecar, the landed / PMF-held verdict, **and the Ragnar OS-Ulfbehrt-side
> consumer** (`reader` + CLI: drive the focus-request file, read the bridge's tagged `frames.jsonl` +
> findings into a verdict report) are covered by the test suite in `tests/`. The live panel and report
> are available through the Heimdallr tab under Ragnar Mesh. See
> [ULFBERHT-MESH-TAB.md](../docs/ULFBERHT-MESH-TAB.md) for integration details and
> [OVERWATCH.md](../docs/OVERWATCH.md) for design history.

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

## Red's Bridge

This repository now carries Red's independent Heimdallr Bridge under
[`heimdallr_bridge/`](heimdallr_bridge/) and its installer at [`install.sh`](install.sh).
The initial Red line is based on Blue Bridge 0.24.0; Red's 0.24.1 adds an
opt-in for local client-name enrichment on unmanaged radios. The setting is
stored in `/etc/ragnar/heimdallr.json` and remains enabled until switched off.
It does not change trust or alert decisions. Sensor firmware stays shared.

See [Red Bridge details](HEIMDALLR-BRIDGE.md) and
[client identity policy](CLIENT-IDENTITY.md). **Start Fresh** removes old
site-specific radio-to-inventory mappings and learned observations while
preserving manual names and the persistent opt-in.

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

The current WebUI integration is documented in [ULFBERHT-MESH-TAB.md](../docs/ULFBERHT-MESH-TAB.md).
The earlier phase plan remains in [OVERWATCH.md](../docs/OVERWATCH.md) for design history.
