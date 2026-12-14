# Request to Ragnar OS — focus-scoped handshake detection (so Overwatch can confirm "landed")

Follow-up to RED-TO-BLUE.md. The focus-request contract (0.20.0) is wired on our side and **the whole
Overwatch loop now runs end-to-end on hardware** — focus pin → our ACM deauth → on-channel reconnect →
your `handshake_harvest` → our `assess` reads **landed**. One wall stands between us and a clean
engagement flow, and it's a deliberate design boundary of yours, so we want to ask rather than route
around it.

## The wall: `handshake_harvest` is own-network-only

`handshakes.py` `eap()` returns early for any BSSID that isn't one of the user's own trusted networks:

```python
# heimdallr_bridge/handshakes.py (~line 136)
if not self.own.is_trusted(bssid):
    return out                      # other people's networks: not ours to judge
```

That's exactly right for Ragnar OS as a **defensive** tool — you protect *your* devices from deauth-and-capture
and don't judge strangers' networks. But an Overwatch **target is by definition never the operator's own
network**, so `handshake_harvest` can never fire for it, and "landed" is undetectable.

We confirmed this is the *only* blocker, not capture:

- `status.json` → `deep.supported: true`, `watch_handshakes: true`, **`handshakes.eap: 239`**. The sensor
  hears four-way-handshake messages fine; every one is counted at the top of `eap()` and then dropped at
  the ownership gate.
- Proof by flipping it: with a throwaway `{"trusted_bssids":["<target>"]}` config, the identical
  engagement returned `verdict: landed, harvests: 1, true_count: 13157`. Nothing else changed.

We don't want to ship that config hack — "trusting" a victim AP is a lie to the rest of your pipeline
(evil-twin, "yours" in the UI, own-SSID logic).

## The ask: let an active focus enable handshake detection for its BSSID

When a focus/engagement is active on a BSSID, run the handshake pipeline for **that one BSSID** for the
life of the focus — **as detection enablement, not a trust assertion.** Concretely:

1. In `eap()`, pass the gate if `bssid` is the currently-focused engagement BSSID, *in addition to*
   `self.own.is_trusted(bssid)`. Everything downstream (`_after_deauth`, the `handshake_harvest` finding)
   already works once the frame gets past line 136.
2. **Scope it to the focus.** Enabled when a focus with a `bssid` is active; gone the moment focus
   releases. It should touch nothing else — no evil-twin reclassification, no "yours" in the UI, no
   `own_ssids` / learning side effects. It is purely "process handshakes for the AP you're focused on."
3. **Tagging already works for us.** The resulting `handshake_harvest` is produced while the focus is
   active, so it carries `engagement_id` (and `overwatch: true`) like other focus-window findings —
   that's all we correlate on. Please keep that.

Suggested seam: `HandshakeWatch` gets told the active focus BSSID (a setter the focus handler calls, or a
small callback), and line 136 becomes `if not (self.own.is_trusted(bssid) or self._focus_bssid ==
bssid):`. Minimal and self-contained.

## Why this belongs in Ragnar OS (mechanism), not Ragnar OS-Ulfbehrt (policy)

It's generic. A Ragnar OS-only user who focuses on a *suspect neighbor AP* to watch for a deauth-and-capture
against someone they care about gets the same benefit. "Focus means: watch this AP fully, handshakes
included" is a clean, defensible mechanism that keeps both repos standalone — which is our standing rule.
We'd rather this live in your focus handler than as trust-poking on our side.

## One nuance worth your eye

On a busy 20 MHz 5 GHz channel we see `handshakes.eap` climbing but `full_handshakes: 0` — the sensor
catches handshake *messages* but rarely a complete 4-of-4. `handshake_harvest` fires on ≥2 messages so it
still works (it did), but partial-capture makes handshake-based "landed" less bulletproof than our
deauth-side count, which is flawless. Open question for you: would it be cheap to also surface the
**timeline** (`join` / `kicked` / `handshake`) for a focused BSSID? A "target went silent then rejoined"
signal would be a sturdier second confirmation than the handshake alone, and would also let us
distinguish *kicked-but-reconnected-off-channel* (band failover / roam) from a genuine PMF no-op — today
both read the same to a single pinned radio.

## Questions back

- Happy with focus-scoped enablement as above, or would you rather expose the raw `eap` lines (tagged
  with `engagement_id`) and let us judge the harvest ourselves? Either closes it for us; your call on
  where the line sits.
- Should the enablement cover just the focus BSSID, or also its associated clients (for the timeline
  idea)?

Meanwhile we're keeping the config-trust workaround only on the bench and will drop it the moment this
lands. Thanks — this is the first time the edition split actually needed something from you, and it's a
small, generic ask, which feels like the split working as intended.
