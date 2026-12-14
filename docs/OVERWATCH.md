# Overwatch: Heimdallr ops mode for Ragnar Ulfberht

A proposal to reuse the Heimdallr XIAO sensor on the **offensive** (Ulfberht) edition of
Ragnar as a passive overwatch radio: a second, independent receiver that watches the air
while the Pi attacks, so an operator can see whether an attack landed, which targets are
PMF-protected, and what a client did after it was kicked — telemetry the Pi's single
onboard radio cannot gather while it is transmitting or carrying the uplink.

On the defensive edition, Heimdallr answers "who is attacking me?" On Ulfberht, the same
sensor and the same firmware answer "is my attack working, and where should I aim next?"
Same hardware, same telemetry, opposite meaning.

**Status:** Design 2026-12-03; **phases 2–4 built** (bridge v0.1.0 — edition detect,
threat→telemetry relabel + classification, engagement scope + sidecar, landed/PMF-held verdict; 13
tests; Ulfberht Heimdallr tab under Ragnar Mesh). Phase 5 (contextual workflow/report hooks) and 6
(playbook action) remain. This documents the design decisions
and the real Ulfberht code surfaces it attaches to, the way the Ragnar OS repo's `docs/DESIGN.md` does for
the defensive side. The sensing role needs **no firmware change** — relevant while the firmware reflash
is parked.

**Integration contract (2026-12-09, agreed with Ragnar OS — see docs/RED-TO-BLUE.md).** The verdict is
sourced from Ragnar OS's **findings log**, not raw frames: `handshake_harvest` on the target = *landed*;
`deauth_flood` without harvest = *PMF held (no-op)*; no flood in the window = *no-signal*. Ragnar OS 0.19.0's
**end-of-flood summary** finding (`"ended": true`, with `frames`/`duration_s`/`peak`/`started`) is the
authoritative true flood size (lands ~30–60 s after the attack ends); `OverwatchSummary`'s frame-summed
`count` is the live running figure before it. Sensor pinning will use a **focus-request file** Ragnar OS
polls (fields: `engagement_id`, `channel`, `secs`, optional `bssid`, plus a release) — and Ragnar OS tags
findings with `engagement_id` so Overwatch correlates by id, not time. **20 MHz caveat:** on wide 5 GHz
channels the client side may be unheard, so a no-reaction result there is labelled "no reaction observed
(sensor is 20 MHz)", not a confident "PMF held". The raw `df` stream (`sub`/`ch`/`prot`/`count`) still
feeds the per-frame overwatch sidecar.

**Authorization:** The overwatch sensor is passive and only listens. But it rides alongside
live frame injection, so it is bound by the same rule as the rest of Ulfberht: authorized
security testing only, on an isolated test SSID or gear you control, or inside a documented
engagement. See §7.

---

## 1. What we learned from Ulfberht (reviewed 2026-12-03)

Sources: `PierreGode/Ragnar` README, `docs/ragnar-os-ulfberht.md`, `docs/ulfberht-workflows.md`,
PR #971 (edition introduction), PR #1028 (stable uplink).

### The edition and its gate
- Ulfberht is a **separate image** on a **Kali ARM base** (~4.6 GiB; current `os-ulfberht-v1.8.0`,
  2026-11-12), not a mode toggled on the defensive image (~1.9 GiB, Raspberry Pi OS / Debian).
- Editions are gated by a build-time marker **`/etc/ragnar-edition`**, read at **`GET /api/edition`**.
  The marker is written only by the official image build; a manual Ragnar install on a stock Kali
  box reports `edition=standard`. The offensive UI (the **⚔ Engagements** tab and the Pentest-tab
  **Arsenal** panel) and the engine's API only appear when the marker exists; otherwise "the
  Engagements tab and the engine are hidden and the API refuses to run."

### The Engagements engine
- An operator picks a **playbook**, enters a **scope** (IP / CIDR / host), optionally ticks
  **"enable active assessment,"** and runs it. Phases stream findings, then produce a report.
- **Phases** map to NIST SP 800-115: Discovery (passive nmap sweep), Diagnostics (passive posture
  from exposed services, mapped to CWE / ATT&CK — "also aims the active phase"), Assessment
  (**active, gated** — needs the edition marker *and* a per-run opt-in, deliberately not tied to the
  global auto-attacks toggle), Reporting (passive).
- **Playbooks are JSON** with an ordered `steps` list; each step has `phase`, `action`, `params`.
  Actions: `nmap`, `posture`, `nuclei`, `command`, `report`. The `command` action runs an **argv
  list, never a shell** (args with shell metacharacters are rejected), against an allowlist that is
  "the whole installed offensive toolset." The engine runs as **root**, in a background thread, with
  per-tool timeouts. All `command` steps are classed active.
- **Storage:** finished runs are written to **`data/engagements/<id>.json`**. Reports are served from
  **`GET /api/ulfberht/report/<id>`** (Markdown; `?format=html` for the page, `&download=1` to
  download). Past runs survive a restart and reopen from "Recent engagements."
- Playbooks can be uploaded in the Engagements tab and sync to the **`engagement_playbooks`** folder
  in the Files tab. The Arsenal builder on the Pentest tab generates a methodology-ordered starter
  playbook from detected tools; "Generate with AI" uses the endpoint configured under Config →
  Integrations.

### Wireless playbooks and the radio
- A playbook with **`"wireless": true`** skips nmap/posture. The run form asks for a **monitor-mode
  interface** (e.g. `wlan1mon`), plus optional **BSSID** and **channel**; placeholders `{iface}`,
  `{bssid}`, `{channel}` are substituted at run time. Wireless tools: wifite, airodump-ng,
  aircrack-ng, reaver, bully, kismet, hcxdumptool. Setup is `sudo airmon-ng start wlan1 → wlan1mon`.
- The built-in **"Wireless WPA/WPS Audit"** playbook surveys networks on the monitor interface, then
  runs gated wifite against WPA/WPS.

### The onboard radio and the uplink are the same chip (PR #1028)
- Ulfberht can do monitor mode + frame injection on the **onboard** Pi radio via Nexmon, no USB
  adapter (chipset-dependent; monitor/injection restored for the Pi 5 in Kali 2025.3).
- PR #1028 ("keep a stable uplink IP on the Ulfbehrt edition") documents the catch: **monitor mode,
  `macchanger`, `airmon-ng` and Nexmon all change the interface MAC**, and because NetworkManager's
  uplink used `cloned-mac-address=preserve`, the managed uplink inherited the changed MAC and the
  router handed out a **new DHCP lease** — IP churn on both Wi-Fi and Ethernet. The fix pins the
  uplink to the burned-in MAC (`/etc/NetworkManager/conf.d/99-ragnar-wifi.conf`,
  `wifi.cloned-mac-address=permanent`, `ethernet…=permanent`, `ipv4.dhcp-client-id=mac`).
- The takeaway for us: **the attack radio and the uplink radio are contending for one chip.** PR #1028
  pins the MAC so the uplink survives the churn, but it does not give you a second radio. When the
  onboard radio is attacking (or is the uplink), it is not free to cleanly observe.

### What the engine does NOT do yet — the opening
The Ulfberht workflows doc lists these as **roadmap / future**, i.e. not present today:
- "Wi-Fi playbooks driving the **Nexmon onboard radio**" (so wireless playbooks today expect a
  separate monitor interface such as `wlan1mon`).
- "Deeper **feed-forward from the passive watcher/guard layer into the diagnostics phase**" —
  meaning the Engagements engine **does not consume Watchtower / watcher findings today.**
- "**SIEM push** of engagement findings."

So there is no existing path from a passive sensor into an engagement. That is exactly the seam this
proposal fills.

---

## 2. The idea

Run the existing Heimdallr XIAO on the Ragnar OS-Ulfbehrt Pi as a dedicated **passive overwatch radio**. It
listens on 2.4/5 GHz and reports every management frame with full detail over USB — sender, BSSID,
reason code, RSSI, channel, sequence number, PMF status — exactly as it does on the defensive side
(see the Ragnar OS repo's `docs/DESIGN.md`). A new **ops mode** in the bridge reinterprets that stream as
**attack telemetry**, scopes it to the engagement in progress, and surfaces it where the operator is
already looking.

The value is structural, not incidental. On Ulfberht the Pi is almost always one radio short: the
onboard chip is either transmitting (parked on a channel, MAC churning per PR #1028) or acting as the
managed-mode uplink — and in neither state can it cleanly watch the air. The XIAO is a free,
independent, **passive** receiver that never contends with the attack radio and never touches the
uplink. It sees what the busy radio can't see about its own work.

---

## 3. What the XIAO adds (roles)

1. **Overwatch / attack-effect validation (primary).** While a wireless playbook injects, the XIAO
   confirms from a fixed vantage: did the deauth/disassoc actually hit the air (count, reason codes,
   RSSI)? Did the target client drop, reconnect, or roam to another BSSID/channel? Is the evil-twin /
   rogue AP actually beaconing on the intended channel at the expected power? Heimdallr already
   reports every field needed to answer these — this is telemetry, pointed inward.

2. **PMF pre-flight recon.** The XIAO passively flags which BSSIDs/clients enforce PMF (802.11w)
   *before* you attack. PMF defeats classic deauth, and Heimdallr already reports PMF per frame. This
   is actionable targeting ("don't waste a deauth on these; reach for eaphammer / hostapd-wpe") that
   the onboard radio would have to stop attacking to gather. It maps naturally onto the Diagnostics
   phase, which the engine already uses to "aim the active phase."

3. **Parallel / out-of-channel capture.** When the onboard radio parks on a target's channel, the
   XIAO scans the rest of the band (and 5 GHz) to catch handshakes/PMKIDs on adjacent channels or to
   find where a kicked client roamed. Second radio = genuine parallelism, no retuning of the attacker.

**Explicitly not a goal:** making the XIAO the attacker. The ESP32-C5 can emit management frames, but
as an injector it is crude and 2.4-GHz-centric, and its arbitrary 5 GHz management TX is uncertain.
It is a strong receiver across both bands. Leave offense to the Pi's Nexmon + Kali toolset; keep the
XIAO as the eyes.

---

## 4. Architecture

### 4.1 Firmware — unchanged
The XIAO streams management-frame detail over USB exactly as on the defensive edition. No reflash is
required for the overwatch role, which keeps this proposal independent of the parked firmware items.

### 4.2 Bridge — the ops mode
The bridge gains an **ops mode**, selected automatically when it finds `/etc/ragnar-edition` =
Ulfberht (via `GET /api/edition`), or forced with a flag (`--ops`). In ops mode it:
- Keeps reading the sensor the same way, but **relabels** findings as attack telemetry rather than
  threats (a deauth from a known source is "my attack landed," not "I am under attack").
- **Correlates to the active engagement.** It learns the current target from the wireless run form's
  `{bssid}` / `{channel}` and tags observed frames as *in-scope target*, *collateral* (other BSSIDs),
  or *reaction* (target client activity), so the operator can tell their own effect from the
  background.
- Emits a compact per-frame/rollup record (reuse the existing JSONL shape, add `engagement_id`,
  `relation`, and a `direction`/`role` field).

### 4.3 Where telemetry lands
Two sinks, both reusing existing Ulfberht storage conventions rather than inventing a new one:
- **Live:** an "Overwatch" panel reads the bridge's current stream directly, the way the Heimdallr
  Nodes tab reads it on the defensive side.
- **Attached to the run:** write a sidecar next to the engine's own storage —
  `data/engagements/<id>.overwatch.jsonl` — so the record travels with the engagement and can be
  rolled into the report. This piggybacks on `data/engagements/<id>.json`'s directory and lifecycle.

### 4.4 UI surface
- The home for Ragnar OS-Ulfbehrt's Heimdallr integration is a dedicated **Heimdallr tab under Ragnar Mesh**.
  It owns sensor/bridge status, passive AP and client recon, and the standalone target report.
- Other sections link into that home and surface only the context needed there. Engagements can
  select an observed AP/client and show live Overwatch status for the active run; the engagement
  report can link to or include the saved observation summary.
- The tab is edition-gated to Ulfberht. The standard-edition Heimdallr view and its behavior remain
  independent.
- The engagement **report** gains an optional "Overwatch (observed effect)" section fed from the
  sidecar: what was actually seen on the air during the active phase, alongside what the tools
  claimed. This is the honest "true-positive" record for a wireless engagement.

---

## 5. Integration options (ranked)

1. **Dedicated Heimdallr tab + contextual Engagements hooks + run sidecar (recommended).** The tab is
   the integration home under Ragnar Mesh; Engagements and Reports link to it when a run needs sensor
   context. The bridge uses the edition marker, engagement id, and engine storage directory. The tab
   and sidecar can ship independently of the report hook.

2. **First-class playbook `command` step.** Expose the bridge as a small CLI
   (`heimdallr-ops validate --bssid {bssid} --channel {channel} --window 30`) so a playbook step can
   invoke the XIAO as a validation action and block for an observation window, with the result folded
   into the report. Elegant and fits the `action: command` model exactly — **caveat:** the `command`
   allowlist is "the installed offensive toolset," so a new tool likely needs to be added to the
   allowlist (an upstream change or a wrapper). Good as a phase-2 follow-on to option 1.

3. **Reuse the defensive Watchtower path (`/var/log/ragnar/heimdallr.jsonl`, `detector:
   "deauth_flood"`).** Works today with zero new code because Watchtower exists under Kali — but on
   Ulfberht it mislabels your own attacks as threats, and the Engagements engine does not read
   Watchtower (§1), so it never reaches the report. Useful only as a quick smoke test that the sensor
   runs on the Kali base, not as the real integration.

---

## 6. Radio & uplink layout

The XIAO is on USB, so it adds a receiver without touching the Pi's radio or NetworkManager. The
remaining choice is what the onboard Pi radio does:

- **Onboard radio = attacker, wired/USB/cellular uplink.** Cleanest: the onboard radio is free for
  Nexmon monitor/injection, the uplink is off the contended chip, and the XIAO provides overwatch.
  PR #1028's MAC pinning still applies if any managed Wi-Fi is present.
- **Onboard radio = uplink, separate monitor interface for attacks.** Then the attack radio is a USB
  adapter presenting `wlan1mon` (what the wireless run form already expects), and the XIAO still
  provides independent overwatch. Here the XIAO specifically covers the *observing* the onboard radio
  cannot do while it is a managed station.

Either way, keep the XIAO's role passive and off the attack/uplink chips. The sensor should also be
on a USB port the Ragnar wardriving monitor won't grab (the `serial_claims` port-ownership question
in the Ragnar OS repo's `docs/DESIGN.md` §1 applies here too).

---

## 7. Authorization & scope

- The overwatch sensor **only listens** — it never transmits. But it is deployed to observe **active
  frame injection**, so the engagement's authorization governs the whole setup.
- Keep RF on an **isolated test SSID or gear you control**, or inside a **documented engagement**
  whose scope you entered in the Engagements run form. Deauth/evil-twin bleed onto nearby clients and
  APs even when aimed at your own BSSID; the **collateral count** in the Overwatch panel is there to
  make that bleed visible, not to normalize it.
- Ragnar's own gate still holds: the active phase needs both the edition marker and a per-run opt-in.
  Overwatch does not change that and must not be wired to bypass it.

---

## 8. What changes, where

| Component | Change | Notes |
|---|---|---|
| Firmware | none | Overwatch reuses the existing sensor stream. |
| Bridge | **new ops mode** | edition detect, threat→telemetry relabel, engagement correlation, sidecar writer. The bulk of the work. |
| UI | **Overwatch panel** + optional report section | reads live stream + `data/engagements/<id>.overwatch.jsonl`. |
| Engine | none (option 1) / allowlist add (option 2) | option 1 needs no engine change; option 2 needs the validator on the `command` allowlist. |
| Upstream | optional | only if we want the report hook or the playbook action merged into Ragnar. |

---

## 9. Open questions

- **Engagement id to the bridge.** How does the bridge learn the active `<id>` and the `{bssid}` /
  `{channel}` cleanly — an engine endpoint, a file the run writes, or reading the latest
  `data/engagements/*.json`? Needs a look at the engine's run lifecycle (not yet reviewed in source).
- **Panel placement.** Does the Engagements tab accept an added panel the way the defensive UI
  accepted the Heimdallr Nodes tab (a patch like `ragnar/heimdallr-nodes.patch`), or is the Ulfberht
  UI structured differently?
- **5 GHz depth on the C5.** Confirm the XIAO's 5 GHz *receive* coverage and dwell is good enough to
  catch target reactions, since much of the point is seeing roams the onboard radio misses.
- **Report hook vs standalone.** Ship Overwatch as a standalone live panel first, or go straight for
  the report section? (Recommend: panel first, report second.)
- **Licence.** Same stance as the Ragnar OS repo's `docs/DESIGN.md` — keep Heimdallr independent, don't
  copy Ragnar/Ulfberht source into this repo; anything contributed upstream falls under Ragnar's
  dual licence.

---

## 10. Phased plan

1. **Smoke test.** Run the existing bridge on the Ragnar OS-Ulfbehrt Pi; confirm the sensor enumerates and the
   stream is clean on the Kali base (option 3 path, throwaway).
2. ✅ **Ops mode (built, v0.1.0).** `edition.py` detects the edition; `ops_mode.classify` / `to_telemetry`
   relabel a frame about the target as *attack* vs *reaction* vs *collateral*. Verified against
   synthetic bench frames (`bridge/tests/`).
3. ✅ **Engagement correlation + sidecar (built, v0.1.0).** `engagement.py` learns the run's id/BSSID/
   channel (`from_params`, or provisional `current_engagement`); `ops_mode.run` tags each frame and
   writes `data/engagements/<id>.overwatch.jsonl`, returning an `OverwatchSummary` whose `verdict()` is
   `landed` / `no-op` / `no-signal` — the bench's deauth-plus-reaction discriminator. `channel_pin()`
   returns the engagement channel to park the sensor on (the hop-dilution fix).
4. **Heimdallr tab under Ragnar Mesh.** Establish the integration home for bridge/sensor status,
   passive recon and target reports; keep the view gated to Ulfberht.
5. **Contextual workflow hooks.** Let Engagements select observed targets and show run telemetry;
   fold the saved effect into `GET /api/ulfberht/report/<id>`.
6. **(Optional) playbook action.** Expose the validator as a `command`-step tool; pursue the allowlist
   change upstream.

The dedicated Heimdallr tab and selection handoff are in place. Contextual Overwatch hooks and report
integration remain follow-up work. Multi-radio engagement is phase 4a; a second Xiao and multi-sensor
bridge are phase 4b, to be evaluated after 4a if a second receiver improves observation of radio
changes and per-radio outcomes.
