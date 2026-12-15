# Heimdallr integration for Ragnar OS-Ulfbehrt

> **Active development:** This integration is a work in progress. Features and update procedures may change. Use it on an authorized test bench and review release notes before updating.

A companion to [Heimdallr](https://github.com/babular-24365/heimdallr) for the **offensive**
(Ulfberht) edition of [Ragnar](https://github.com/PierreGode/Ragnar). It reuses the same Seeed XIAO
ESP32-C5 sensor — unchanged firmware — as a passive **overwatch radio**: a second, independent
receiver that watches the air while the Pi attacks, so an operator can see whether an attack landed,
which targets enforce PMF, and what a client did after it was kicked. Telemetry the Pi's single
onboard radio can't gather while it's transmitting or carrying the uplink.

Where Heimdallr on Ragnar OS answers *"who is attacking me?"*, Heimdallr on Ragnar OS-Ulfbehrt answers *"is my attack working,
and where should I aim next?"* Same hardware, same telemetry stream, opposite meaning.

> **Status: proof of concept in progress.** The Ragnar OS-Ulfbehrt-side `ops engage` CLI and passive `ops recon` inventory
> are being developed here. Recon reads Ragnar OS's learned AP/client snapshots and labels clients by last
> observation; it does not scan or transmit. See [docs/ENGAGEMENT-LAYER.md](docs/ENGAGEMENT-LAYER.md) for the
> agreed workflow and phase order.

## Authorization

The overwatch sensor **only listens** — it never transmits. But it's deployed to observe **active
frame injection**, so it's bound by the same rule as the rest of Ulfberht: **authorized security
testing only**, on an isolated test SSID or gear you control, or inside a documented engagement whose
scope you entered. The sensor must never be wired to bypass Ragnar's active-phase opt-in.

## How it relates to the other pieces

| Piece | Repo / source | Role here |
|---|---|---|
| XIAO sensor + firmware | [heimdallr](https://github.com/babular-24365/heimdallr) on Ragnar OS | Reused **unchanged** — streams management-frame detail over USB. |
| Ops-mode bridge | this repo, `bridge/heimdallr_ops/` | Reinterprets that stream as attack telemetry, scopes it to the active engagement. |
| Ragnar Ulfberht | [PierreGode/Ragnar](https://github.com/PierreGode/Ragnar) | The offensive Kali-based edition the sensor rides alongside. |

Because the firmware is unchanged, the overwatch role needs **no reflash** — it reuses the sensor
you already have.

## Compatibility

The following versions were observed together on the Ragnar OS-Ulfbehrt test Pi.

| Component | Version |
|---|---|
| Heimdallr Bridge | 0.21.4 |
| XIAO ESP32-C5 firmware | 0.7.1 |
| Ragnar revision | `2e5a1a6` |
| Ulfbehrt integration patch | 0.1.9 |

Ragnar and Ulfbehrt patch versions are tracked separately. The [patch catalog](integration/ulfberht-ragnar-patch.json)
records each patch's source revision and checksum. Check patch readiness in
**Ragnar Mesh → Heimdallr → Settings** before updating Ragnar. The test Pi reported a
remote repository access error during a later readiness check, so future update
checks still need verification on private repository installations.

## Auto engagement interface

In `ops engage --mode auto`, Ragnar OS-Ulfbehrt can prepare a selected wireless adapter for the engagement. If
neither `--adapter` nor `--iface` is supplied, it lists managed/monitor interfaces and prompts for
one. `--adapter wlan1` temporarily changes that adapter to monitor mode, tunes it to the selected
target channel, then restores its previous interface mode, channel, and up/down state when the run
ends. This requires `iw`, `ip`, and sufficient privileges. Drivers may reject monitor mode or a
channel; in that case Ragnar OS-Ulfbehrt reports setup failure and does not fire. Use `--iface wlan1mon` to use a
monitor interface that you prepared yourself, without Ragnar OS-Ulfbehrt changing its mode.

## Guided engagement selection

Run `sudo python3 -m heimdallr_ops engage --id <new-id>` without `--bssid` or `--ssid` to
choose an observed AP radio from recon. If no client scope is supplied, Ragnar OS-Ulfbehrt offers clients last
observed on that AP, broadcast, or manual MAC entry. In auto mode, it then offers a wireless
interface. Ragnar OS-Ulfbehrt then prompts for a count from 0 to 128, defaulting to 10; `0` runs continuously for
the configured fire duration. An explicit `--count` skips that prompt. The final confirmation shows
the SSID, BSSID/channel, client scope, attack count, and adapter before Ragnar OS-Ulfbehrt changes interface mode
or fires. Client observations are historical; they do not prove current association. The explicit
`--bssid`/`--ssid`, `--client`/`--broadcast`, `--count`, `--adapter`, and `--iface` options remain
available.

For a known sibling radio, `--reconnect-channel <channel>` captures the initial deauth burst on the
target channel, retunes the sensor to the sibling channel, and continues the remaining directed
bursts while listening there. For a radio on an unknown channel, `--reconnect-scan` enables the
firmware's bounded sweep outside its normal channel plan after the initial burst. The bridge restores
the previous sensor settings when the engagement ends. Reports distinguish APs first heard during
the run from client join/roam events actually recorded in the bridge timeline; a sweep can discover
an AP without observing a client's reassociation.

## Target report

`sudo python3 -m heimdallr_ops report` combines the bridge's AP and client observations with saved
Ragnar OS-Ulfbehrt engagement records. It summarizes PMF, per-radio outcomes, directed client history, and broadcast
runs. Client data is last-observed history, not proof of current association. Radios advertising the
same SSID are listed as observations; this does not establish that a client roamed between them. Use
`--bssid` for one radio or `--json` for structured output.
Add `--refresh` to reassess saved runs against the bridge logs currently available and update their
saved records before printing. Older log lines that have rotated out cannot be reconstructed.
To make the same report available in the Ulfberht Heimdallr tab, run `sudo python3 -m heimdallr_ops
report --publish`. This writes an atomic, read-only snapshot to
`/var/lib/heimdallr-red/target-intel.json`; successful engagements refresh it automatically.

## Layout

```
docs/OVERWATCH.md         the design: what Ulfberht does, what the XIAO adds, how it attaches
bridge/heimdallr_ops/     Ragnar OS-Ulfbehrt CLI: recon selection, engagement orchestration, and target reports
bridge/README.md          how the ops-mode bridge is meant to run
```

## Licence

MIT (see [LICENSE](LICENSE)) for this repo's own code and docs. It does not cover Ragnar or Ulfberht
source, which stays under Ragnar's own licence.
