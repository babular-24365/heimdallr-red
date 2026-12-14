# Ragnar OS-Ulfbehrt's offensive layer — scoping for coordination

**The point up front:** Overwatch works, but it's a *passive reader* and its roadmap (panel → report) points
*into* Ragnar's UI. The live bring-up and your "give Ragnar OS-Ulfbehrt more freedom / let it shine" instinct both say the
value lives somewhere we haven't built: a **standalone engagement-orchestration + intelligence layer** that
drives the attack, validates it with the sensor, and remembers what it learned — run from Ragnar OS-Ulfbehrt's own shell,
not bolted inside Ragnar's engine. This doc scopes that layer and lists the decisions to make together.

The first `ops engage` proof of concept is implemented locally. Recon is now the first workflow step and
is being added as a read-only view over Ragnar OS's existing observations; this document tracks the agreed order.

## 0. What the hardware runs taught us (2026-12-09)

- The full loop works: pin → deauth → on-channel reconnect → Ragnar OS `handshake_harvest` → `assess` = **landed**.
- The undercount fix holds live (`true_count` in the thousands vs ~55 at trigger).
- Three real limits surfaced that the *intelligence* layer should capture, not just the verdict: **band
  failover** (a 5 GHz kick pushes a dual-band client to 2.4 GHz, off a single pinned radio's view), the
  **20 MHz** receive limit, and that "landed" needs the sister band gone or the client won't reconnect
  on-channel. These are per-target facts worth *recording*, not one-off caveats.

## 1. The two-layer frame (this settles "based on Ragnar OS vs. Ragnar OS-Ulfbehrt shines")

They aren't a trade-off — they're different layers:

- **Sensing layer — stays Ragnar OS.** Firmware, bridge, frame schema, focus, `handshake_harvest`, timeline.
  Ragnar OS-Ulfbehrt never reinvents this; Ragnar OS is good at it and cooperative (0.21.0 proves the split flexes). Ragnar OS-Ulfbehrt stays
  *based on Ragnar OS* here.
- **Offensive layer — this is Ragnar OS-Ulfbehrt, and it's empty today.** Orchestration, offensive judgment, campaign
  intelligence, Ulfberht-stack efficiency. Ragnar OS-Ulfbehrt *shines* here, and almost none of it needs Ragnar OS.

**Principle to adopt:** where Ragnar OS's output is framed defensively, Ragnar OS-Ulfbehrt derives its own offensive read from
raw data rather than asking Ragnar OS to re-frame (e.g. "target leaks a crackable PMKID = opportunity" is Ragnar OS-Ulfbehrt's
to compute, leaving Ragnar OS's `pmkid_exposed` defensively pure). Caveat: that needs raw observations Ragnar OS
doesn't log today — so it's a *when-we-actually-need-it* ask, not a preemptive one.

## 2. Why standalone orchestration is the center (not deeper engine integration)

The existing roadmap (OVERWATCH.md phases 4–5) integrates Overwatch *into* Ragnar's Engagements UI. Two
hard facts argue for flipping the priority toward a Ragnar OS-Ulfbehrt-owned CLI instead:

1. **The engine can't run our attacks.** `aireplay-ng` isn't on the engine's `command` allowlist — our own
   playbook already says to run precise deauths "from Ragnar OS-Ulfbehrt's shell, where the allowlist does not apply." The
   clean, countable, overwatch-validated attack is *inherently* outside the engine.
2. **The engine doesn't consume watcher findings** (OVERWATCH.md §1) — there's no seam from a passive sensor
   into an engagement today anyway.

So the precise loop lives in Ragnar OS-Ulfbehrt's shell regardless. Lean into it: make a **standalone `ops engage` CLI**
Ragnar OS-Ulfbehrt's primary surface, and treat the Ragnar panel/report/playbook hooks as *optional ways to surface* its
results, not the main event. This is exactly the "freedom" — Ragnar OS-Ulfbehrt isn't gated by Ragnar's allowlist or run
lifecycle.

## 3. Proposed components

**A. Passive recon — `ops recon` (new first step).** Read Ragnar OS's existing AP and client snapshots and show
SSID, BSSID, channel, security/PMF, signal, and when the AP/client was last observed. It is a read-only view:
no active scan, no changes to Ragnar OS, and no attack. Client entries are historical observations and must not
be represented as proof of a current association. The operator reviews the inventory and selects the AP and
client for an engagement.

**B. Engagement orchestrator — `ops engage` (the shine).** One command replaces today's manual six-step
dance:
```
review recon → choose AP/client → focus (pin sensor) → fire attack → dwell → assess → release → record result
```
It drives the attack tooling directly (aireplay for precise deauth; wifite/others later), scopes the sensor
via the focus file we already built, reads back the verdict, and writes a structured engagement record.
Needs nothing from Ragnar or Ragnar OS beyond what exists (+ 0.21.0 for a clean `landed`).

**C. Target intelligence — the memory Ragnar OS-Ulfbehrt keeps.** Accumulate engagements into a per-target map: PMF
enforcement, kickability, band-failover behavior, observed clients, channel/width, last result. This is the
offensive product Ragnar OS has no reason to make and the engine doesn't keep. Enables "what do we know about this
target" and "what changed since last time."

**D. Surfacing (repurposed phases 4–6).** Ragnar OS-Ulfbehrt's own `ops report` (standalone), with a dedicated
**Heimdallr tab under Ragnar Mesh** as the Ulfberht integration home. Engagements and Reports add
contextual entry points into that home; a playbook `command` step can follow once the UI seam is clear.

## 4. Decisions to coordinate — "what we really want"

- **D1 — Reprioritize the roadmap?** Elevate the `ops engage` orchestrator (new) ahead of the Overwatch
  panel (old phase 4). *My rec: yes.* The panel surfaces telemetry; the orchestrator is the capability.
- **D2 — How tightly does Ragnar OS-Ulfbehrt drive the attack?** (a) timing only, operator fires; (b) Ragnar OS-Ulfbehrt drives
  aireplay/wifite directly inside `ops engage`; (c) Ragnar OS-Ulfbehrt wraps/observes a Ragnar playbook run. *My rec: (b)
  as the primary standalone mode, (c) later as the engine-integration mode.*
- **D3 — Attack repertoire for v1.** Start with directed deauth (burst `--deauth N` and continuous), the
  thing we've validated. Evil-twin, PMKID capture, disassoc floods later? *My rec: deauth-only v1, designed
  so new attack types slot in.*
- **D4 — Safety guards in Ragnar OS-Ulfbehrt.** Warn + confirm with the observed SSID, require an explicit client or
  broadcast choice, and apply count caps. Network names and observed network identifiers are not
  hard-coded in Ragnar OS-Ulfbehrt. The operator reviews the target details before proceeding.
- **D5 — Intelligence scope + storage.** What Ragnar OS-Ulfbehrt records per target/engagement, in what format, where
  (a Ragnar OS-Ulfbehrt-side `targets.json` / engagement log). No network identifiers are embedded as constants or
  examples; runtime observations remain ordinary local engagement data.
- **D6 — Ulfberht integration depth + order.** Standalone-only for now, or also pursue the engine
  integration (add aireplay — or an `ops` wrapper — to the `command` allowlist; panel; report hook)? *My
  rec: standalone first; pursue the playbook `command` wrapper as the one engine integration worth it,
  since it makes Ragnar OS-Ulfbehrt a first-class methodology step.*
- **D7 — Ragnar OS data needs.** Ride on 0.21.0 (`handshake_harvest`) + the coming timeline tags, or ask Ragnar OS
  for raw engagement-tagged observations so Ragnar OS-Ulfbehrt owns the judgment entirely? *My rec: ride on 0.21.0 now;
  the timeline tags already give the band-failover disambiguation; raw-data ask only when a concrete need
  appears.*

## 4a. Decisions settled (2026-12-09)

- **D1 ✓** Reprioritize — the `ops engage` orchestrator comes ahead of the Overwatch panel.
- **D2 → operator-selectable mode.** `ops engage` supports all three, chosen per run:
  `--mode auto` (Ragnar OS-Ulfbehrt fires the directed aireplay deauth itself), `--mode manual` (Ragnar OS-Ulfbehrt pins the sensor,
  dwells, and assesses; the operator fires in between), `--mode playbook` (Ragnar OS-Ulfbehrt emits / sets up a Ragnar
  wireless playbook for the engagement rather than firing). One tool, three drive modes.
- **D3 ✓** Deauth-only for v1, structured so other attack types slot in later.
- **D4 → warn + confirm, informed by the SSID (settled).** No hard allowlist or hard-coded network names:
  Ragnar OS-Ulfbehrt warns and requires an explicit confirmation before firing. The
  confirm **resolves the target BSSID to its broadcast SSID** (from the sensor's learned APs) and shows it,
  so the operator sees the familiar network name and catches a wrong target themselves — the
  guard is human recognition, not a hard-coded list. `ops engage` accepts either `--bssid` or an exact
  observed `--ssid`; when an SSID matches multiple AP radios, the operator chooses the BSSID/channel.
  Targeting mirrors aireplay's `-a`/`-c`: the selected AP radio is the `-a` target, and you choose exactly
  one of `--client <MAC>` (directed at one endpoint) or
  `--broadcast` (the whole network's clients, flagged as higher-collateral in the confirm) — never a silent
  broadcast by omission. Count caps apply as attack hygiene. Runtime observations may show any SSID the
  sensor has learned; the displayed name comes from the selected BSSID's observed record.
- **D5 ✓** Ragnar OS-Ulfbehrt-side intelligence store; network identifiers are learned at runtime, never embedded in code
  or documentation.
- **D6 → CLI proof-of-concept first, build toward Full Integration** (panel + report + playbook) as the
  end state.
- **Integration home settled (2026-12-11).** Put the base Heimdallr integration in its own tab under
  Ragnar Mesh, following the established Heimdallr Nodes pattern. Add links and run-specific controls
  in Engagements/Reports only where they improve the workflow. Keep the Ragnar OS-Ulfbehrt view Ulfberht-gated.
- **Expanded wireless work ordered (2026-12-11).** Phase 4a is multi-radio engagement support, with
  explicit per-radio scope and outcomes. Phase 4b is the supplemental Xiao and multi-sensor bridge,
  considered after 4a to determine whether a second receiver materially improves observation across
  sibling radios. The second sensor remains deferred until that need is demonstrated.
- **D7 ✓** Ride on Ragnar OS 0.21.0 (`handshake_harvest`) + the coming timeline tags; raw-data ask to Ragnar OS only
  when a concrete need appears.

## 5. Proposed phasing

0. **`ops recon` passive inventory** — read Ragnar OS's existing AP/client snapshots, show last-observed times,
   and let the operator review the details before choosing engagement inputs. No active scanning or attack.
1. **`ops engage` orchestrator** — standalone, drives aireplay, overwatch-validated, writes a structured
   result. The shine; unblocked by Ragnar; depends only on Ragnar OS 0.21.0 for a clean `landed`.
2. **Target intelligence store + `ops report`** — the per-target map and campaign/engagement reporting.
3. **Ulfberht integration** — the dedicated Heimdallr tab and selection handoff are in place. Next,
   add target-report context and Overwatch results to Engagements/Reports; consider the playbook
   `command` wrapper after that seam is established.
4a. **Multi-radio engagements** — let an operator explicitly include selected sibling radios in a
    run, execute per-radio with clear confirmation, and record a distinct outcome for each BSSID.
4b. **Supplemental sensor and multi-sensor bridge** — after 4a, evaluate whether a second Xiao helps
    observe channel changes or sibling-radio outcomes. Build the additional sensor/bridge support only
    if that improves the measured coverage; keep it as a separate receiver and avoid splitting the
    single-sensor firmware/bridge path unnecessarily.

Dependency: Ragnar OS **0.21.0** (focus-scoped harvest) closes `landed`; Ragnar OS's **timeline tagging** follow-up
feeds the band-failover intelligence in phase 2. Neither blocks starting phase 1's scaffolding.

## 6. Recommendation

Build **phase 1 (`ops engage`) first.** It's where freedom, shine, and the day-one efficiency priority
converge; it turns a six-command manual dance into one validated command; and it needs nothing from Ragnar's
engine. Keep the Ragnar OS dependency strictly at the sensing layer. Then let the intelligence layer and the
engine surfaces follow. The biggest thing I need from you before coding is **D4 (safety-guard policy)** and a
yes/no on **D1/D2** — the rest can firm up as we build.
