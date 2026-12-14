# Handoff to Ragnar OS / Heimdallr — purple-loop bench results + Overwatch integration start

From the two-Pi purple-loop bench (Ragnar OS-Ulfbehrt on Pi 5, Ragnar OS with the Heimdallr sensor on Pi 4).
For the "Ragnar deauth tracing with Forge" session.

---

## 1. What was validated (all 4 cells PASSED, 2026-12-07/08)

| Cell | Band | PMF | Attack | Ragnar OS traced |
|---|---|---|---|---|
| 1 | 2.4 | off | **Lands** | `deauth_flood` + `handshake_harvest` |
| 2 | 2.4 | required | **No-op** | `deauth_flood`, no harvest |
| 3 | 5 GHz | off | **Lands** | `deauth_flood` + `handshake_harvest` |
| 4 | 5 GHz | required | **No-op** | `deauth_flood` (both dirs), no harvest |

PMF defeats deauth on **both bands**; Heimdallr correctly traces every case. `handshake_harvest` is
the reliable discriminator between "frames in the air" (flood) and "victim actually kicked"
(harvest). XIAO decoded 20 MHz on ch 3/8/44/157; 5 GHz APs were pinned to 20 MHz.

Hardware note: Pi onboard Broadcom 43455 (nexmon fw present) gives only a **cooked / Ethernet-linktype
monitor** with no `nexutil` — it cannot inject. 5 GHz injection used an **Alfa AWUS036ACM (MT7612U,
`mt76x2u`)**; 2.4 used an RTL8187. Relevant to Ragnar OS only as context for how the attacks were generated.

---

## 2. Detection-tuning finding (action items for Heimdallr)

**A short, directed (unicast) deauth on 5 GHz can go UNREPORTED while the sensor hops its network
channels under the "Alert" profile.**

Repro:
- Ragnar OS-Ulfbehrt fired `aireplay-ng --deauth 10 -a <AP> -c <client>` (= 640 frames / 10 s) at a WPA3 client on
  **ch 44**. Ragnar OS, "Alert" profile, *"listen only on your networks' channels"* = hopping **3/8/44/157**.
  → **0 findings, 3 consecutive runs.**
- The *same* directed attack on **ch 157** (Cell 3) and **ch 3** (Cell 2) registered fine.
- A **broadcast** deauth on ch 44 registered instantly (even 1 frame → `deauth_broadcast`).
- **Continuous** `--deauth 0` + Ragnar OS **narrowed to ch 44** → tripped `deauth_flood` both directions,
  54–55 frames/10 s.
- XIAO reception on ch 44 was never the issue — it saw the AP's beacons at −45 dBm (33 beacons).

Root cause: with 4-channel hopping, per-channel dwell ≈ 25 %, so the captured directed-deauth count in
the rolling flood window stayed **below the flood threshold** on a grazed channel. Broadcast deauths are
special-cased (always surfaced). A PMF target never disconnects, so there is **no disconnect event
either** — the flood count is the only possible signal, and hopping diluted it below threshold.

Suggested improvements:
1. **Normalize the flood threshold by per-channel dwell** — count deauth frames per second-of-dwell
   rather than per 10 s wall-clock, so a sensor on a channel 25 % of the time trips at ~25 % of the raw
   count. Directly fixes directed-attack under-counting while hopping.
2. **Lower / separate threshold for directed (unicast) deauths**, or a dedicated "targeted deauth"
   finding. A single-client directed deauth is stealthier and arguably more alarming than a broadcast
   flood, but the "Alert" profile currently under-weights it.
3. **Adaptive dwell / pin-on-activity** — when deauth frames appear on a channel, bias dwell toward it
   for a few seconds to confirm, turning a grazing hit into a solid flood count.
4. **Docs / UI** — make explicit (Wi-Fi Defense) that under Alert + multi-channel hopping, a low-rate
   *targeted* deauth may not cross the flood threshold; narrow to the AP's channel for targeted-attack
   hunting. (Extends the existing "#1 silent failure" note to the directed / 5 GHz case.)

---

## 3. Heimdallr integration on Ragnar OS-Ulfbehrt (Overwatch) — starting points

The bench proves the XIAO is a viable passive RF witness for Ulfberht on both bands — the "Eyes for
Ulfberht." Starting points (per `OVERWATCH.md` ops-mode):

1. **The tuning gap above DISSOLVES in Ragnar OS-Ulfbehrt/Overwatch mode.** In passive-Ragnar OS mode the sensor hops and
   doesn't know where the attack will be. In active-Ragnar OS-Ulfbehrt mode, **Ragnar OS-Ulfbehrt knows the engagement's target
   channel — it's the one attacking it.** So Overwatch can **auto-pin the XIAO to the engagement's
   `{channel}`** for the duration: no hopping, no dilution, directed attacks always cross threshold.
   The passive-mode weakness becomes a non-issue precisely where it matters most.

2. **Concrete first integration:** on engagement start, the bridge pins the XIAO to `{channel}`, tags
   its findings with the engagement id, and writes `data/engagements/<id>.overwatch.jsonl`. The engine's
   report gains an **"overwatch" section**:
   - *frames-on-air confirmation* — did my injection actually radiate? (`deauth_flood` seen)
   - *target-drop confirmation* — was the client kicked/reconnected? (`handshake_harvest` seen)
   - *PMF observation* — no-op = flood seen but no harvest = target protected.
   This automates the exact manual Ragnar OS-Ulfbehrt→Ragnar OS correlation we did by hand across the 4 cells.

3. **Built-in "did it work?" verdict for the engine:** `handshake_harvest` present = attack landed
   (Cells 1/3); flood present + no harvest = target protected (Cells 2/4). The engine can label an
   engagement's effectiveness automatically from Overwatch telemetry, and map it into the NIST SP
   800-115 report.

4. **20 MHz constraint carries over:** Overwatch should pin the XIAO to the engagement channel at 20 MHz
   and, for 5 GHz targets, note if the AP is wider than 20 MHz (decode caveat).
