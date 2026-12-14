# Bench rebuild & bring-up checklist

Locked plan (2026-12-04): a two-Pi purple-team bench on a small **isolated office lab network**.

- **Pi 5 (8 GB) → Ragnar OS-Ulfbehrt.** The heavier OS, on the box with the RAM to run it.
  Generates attacks.
- **Pi 4 (4 GB) → fresh Ragnar + Heimdallr (Ragnar OS).** Moves from the remote site to the office.
  Sees and traces the attacks.
- Both join an isolated lab network with the AI model host and maybe a test client or two.

**Authorization:** lab gear you control only. Deauth/evil-twin radiate, so keep every active test
aimed at lab targets and watch for bleed onto the office or neighbour networks. Ragnar OS-Ulfbehrt's active phase
still needs the edition marker *and* a per-run opt-in — don't disable that.

---

## 0. Before you wipe anything

- [ ] **Decide the pending 7c.7 Ragnar OS test.** `deep-scan-test-status`: 7c.1–7c.5 passed, 7c.7
      (busy hour) still pending — a full wipe loses that run state. Either finish 7c.7 on the current
      Ragnar OS Pi first, or accept re-running the deep-scan campaign on the fresh Ragnar OS build (§2 doubles as
      a clean-install test, so a re-run fits there). Don't wipe with 7c.7 unresolved by accident.
- [ ] **Back up what a wipe destroys.** On the Ragnar OS Pi: Heimdallr settings, trust list, and history
      (the bridge keeps these; a full reflash loses them). Any Ragnar config you tuned, the deep-scan
      results so far, and any SSH keys/host identity you care about.
- [ ] **Flag the remote-site gap.** The remote site loses its Heimdallr sensor when the Pi 4 moves —
      tell anyone who relies on it and expect the blind spot until (if) it's replaced.
- [ ] **Gather kit:** both XIAOs + USB-C **data** cables; the PC web flasher; the verified Ragnar OS-Ulfbehrt
      image + its `.sha256`; a fresh Ragnar image; SD cards (or reflash in place); **ethernet for both
      Pis** (wired control plane — see §1); and, if the lab is wireless-only, a USB Wi-Fi adapter for
      Ragnar OS-Ulfbehrt's uplink (§3).

## 1. Stand up the isolated lab network (do this first)

- [ ] Its own SSID/subnet, separate from the office LAN, so lab traffic and attacks don't touch
      production.
- [ ] Add the AI model host (for Ragnar OS-Ulfbehrt's AI playbook generation / Ragnar AI Insights) and any test
      clients.
- [ ] Write down the SSIDs, subnet, and which gear is **in scope** — you'll type scope into the
      Engagements run form, and tick "your networks" in Ragnar OS.
- [ ] **Keep two planes separate.** *Control plane = wired:* ethernet both Pis (and the AI host) to
      the bench switch/router for management and the web UIs. *Wireless = target surface only:* a
      dedicated lab AP + separate test client(s) that Ragnar OS-Ulfbehrt attacks and Ragnar OS watches.
- [ ] **Never put a Pi's uplink on the SSID you'll attack.** A wireless uplink on the target SSID
      gets deauthed along with everything else when Ragnar OS-Ulfbehrt fires — you'd lose that Pi's control plane
      mid-test. (Ragnar OS-Ulfbehrt's onboard radio also can't be both a managed uplink and an injector.)

## 2. Ragnar OS first — Pi 4 → fresh Ragnar + Heimdallr

Rebuild Ragnar OS **before** Ragnar OS-Ulfbehrt, so the office has a working sensor the moment attacks start. This pass
also doubles as a **clean-install test** of the Heimdallr quick start — note any friction to feed back
into the Ragnar OS docs.

- [ ] Physically move the Pi 4 to the office.
- [ ] Uplink the Pi 4 **wired** (or, wireless-only lab, on a management SSID that is *not* the attack
      target) — so Ragnar OS-Ulfbehrt's attacks can't drop Ragnar OS's connection while it's trying to report.
- [ ] Fresh-flash Ragnar (defensive). Change the default `ragnar/ragnar` login.
- [ ] Follow the [heimdallr README quick start](https://github.com/babular-24365/heimdallr#quick-start):
      flash the XIAO, install the bridge, apply the Ragnar patch, reload the UI, tick your **lab**
      networks as yours.
- [ ] Walk `docs/TESTING.md`: confirm the sensor is seen and findings reach Watchtower.
- [ ] (If you deferred it in §0) re-run the deep-scan campaign here.
- [ ] Capture any clean-install friction → doc fixes for the Ragnar OS README / TESTING.md.

## 3. Ragnar OS-Ulfbehrt — Pi 5

- [ ] Wipe the Pi 5. Verify the Ragnar OS-Ulfbehrt image against its `.sha256`, then flash it.
- [ ] First boot headless; open the web UI on `:8000`. Change the Kali `kali/kali` console login.
- [ ] **Pick the radio layout** (OVERWATCH.md §6) — keep the uplink off the SSID you'll attack:
      - *Recommended:* **wired** uplink → onboard Nexmon stays free for monitor/injection, XIAO does
        overwatch later.
      - *Wireless-only lab:* uplink over a **USB adapter on a separate management SSID** (never the
        target SSID), leaving the onboard radio free to inject (the run form expects a `wlan1mon`-style
        monitor interface anyway).
      - Either wireless case: PR #1028's MAC pinning is already in the image; add a **DHCP
        reservation** for the uplink MAC on the lab router as the bulletproof fix for IP churn.
- [ ] Confirm the **⚔ Engagements** tab appears (edition marker present → `GET /api/edition`).
- [ ] Point Ragnar OS-Ulfbehrt's AI integration (Config → Integrations) at the lab AI host if you want AI playbook
      generation.
- [ ] **The Pi 5's XIAO stays idle on Ragnar OS-Ulfbehrt** until the Overwatch ops-mode bridge exists — don't expect
      it to do anything yet. *(Optional smoke test: the throwaway Watchtower path in OVERWATCH.md §5
      option 3, just to confirm the sensor enumerates on the Kali base.)*

## 4. First end-to-end check (the purple loop)

- [ ] From **Ragnar OS-Ulfbehrt (Pi 5)**, run a scoped wireless action against a lab target — e.g. a known deauth on
      a lab SSID/client.
- [ ] On **Ragnar OS (Pi 4 + Heimdallr)**, confirm it's traced: sender, BSSID, reason code, RSSI, PMF,
      channel, sequence — ground truth vs what Ragnar OS-Ulfbehrt actually did.
- [ ] That match is the calibration the whole bench exists for: Ragnar OS-Ulfbehrt generates, Ragnar OS sees it. Note any
      gaps (missed frames, wrong attribution, 5 GHz coverage) as test findings.

## 5. Once it's all up

- [ ] Update the Heimdallr README "Tested on hardware" lines to the new split (Pi 5 Ulfberht / Pi 4
      Ragnar OS) — **after** it's real, not before.
- [ ] Fold clean-install friction into the Ragnar OS README / TESTING.md.
- [ ] When ready to build Overwatch, start at [OVERWATCH.md](OVERWATCH.md) phase 2 (edition detection +
      the threat→telemetry relabel) — the first piece that needs no upstream Ragnar change.
