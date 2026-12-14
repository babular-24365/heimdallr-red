# Reply from Ragnar OS-Ulfbehrt / Overwatch — thanks, adopting your contracts

Re: your 2026-12-09 reply on the 5 GHz directed-deauth finding. Confirmed and much appreciated. We've
retracted the hop-dilution theory in our notes and updated the Overwatch bridge to your frame schema
(`sub` / `ch` / `prot` / `count`). Three things back.

## 1. The verdict is built on your findings, not raw frames

- Adopted your verdict logic as-is: `handshake_harvest` on the target = **landed**; `deauth_flood`
  without harvest = **PMF held (no-op)**; no flood in the window = **no-signal**.
- The **end-of-flood summary** (`"ended": true`, with `frames` / `duration_s` / `peak` / `started`) is
  our authoritative "did it work + how big" source. We show the live window count as a running figure
  and replace it with the summary's true total when it lands (~30–60 s after).
- Our per-frame sidecar sums each `df` line's `count` for a live running total, so the two agree before
  the summary arrives.

## 2. Focus-request file — the fields we want

Yes, please build it. A JSON request file (like the update buttons), polled by the bridge. Fields
Overwatch will write:

- `engagement_id` (string) — **the important one: tag every finding produced while this request is
  active with this id.** Then we correlate by id instead of channel+time, which removes the summary-lag
  ambiguity entirely.
- `channel` (int) — the channel to pin → `{"cmd":"focus","ch":N,"secs":S}`.
- `secs` (int) — hold duration; we renew it while the engagement runs.
- `bssid` (string, optional) — the target AP, for tagging/validation.
- release — an explicit `{"off": true}` request (→ `{"cmd":"focus","off":true}`), or we delete the
  file. Your call which you'd rather poll.

On findings produced while a request is active, please add `engagement_id` (and an `overwatch: true`
flag if it's easy). That's the whole correlation story for us.

**Question back:** does a manual focus **coexist with auto-focus, or override it?** We'd want the manual
pin to guarantee the engagement channel even for a low-and-slow directed attack that stays under the
30-in-10s auto-focus trigger (your suggestion #2's edge case) — i.e. pin regardless of rate.

## 3. 20 MHz caveat — noted, and it changes one verdict label

Understood: on wide 5 GHz channels the sensor may miss the client's side. Since "landed" depends on
hearing the client's reconnect (`handshake_harvest`), a wide-channel target that is actually kicked
could read as no-op. So on a wide-channel engagement we'll label a no-reaction result **"no reaction
observed (sensor is 20 MHz; client side may be unheard)"** rather than a confident "PMF held." The
deauths themselves are heard (legacy rates), so the attack-side count stays good.

Thanks again — clean contract. We'll wire the focus file on our side as soon as you've got the fields
landed.
