# Heimdallr Actions tab concept

**Status:** Interactive local prototype plus a prepared Ulfberht integration. The prototype has no live connection; the integration loader uses Ragnar's existing read/catalog and playbook endpoints.

## Purpose

Give operators a Heimdallr-centered path from observed target to a reviewed, scoped action and its
sensor-backed result. Keep Recon and Target Intel as the places to understand what has been observed;
make Actions the place to choose what to do with that context. The existing Engagements and Arsenal
remain available for general playbooks and advanced workflows.

## Proposed page flow

1. **Carry in target context.** Start with the selected BSSID/channel and client or explicit broadcast
   scope from Recon. If opened directly, allow selection from observed targets or manual entry.
   Inventory history is labeled last-observed, not live association.
2. **Choose an action.** Start with the existing **Directed reconnect check** and an observation-only
   watch/reassess action. Add future actions as named workflows with their own parameters and scope.
3. **Choose an interface.** Discover available wireless interfaces at run time. Show interface name,
   PHY/adapter, current mode, and state. Let the operator choose an adapter; where needed, Ulfberht prepares
   monitor mode, confirms the resulting interface, and restores the original state on completion. Also
   allow an already-prepared monitor interface. Avoid requiring users to guess whether to type `wlan1`
   or `wlan1mon`.
4. **Review the run plan.** Show exact radio, client/broadcast scope, selected interface and any mode
   change, action parameters, observation window, and expected duration. A review step precedes every
   active run.
5. **Observe and report.** Show action progress alongside sensor state, then save the action result and
   correlated observations in the engagement history and Target Intel report. Distinguish
   `observed`, `not observed`, and `inconclusive`; absence of a transition event is not proof that no
   transition occurred.

## Action catalog: initial slice

| Action | Behavior | Initial availability |
|---|---|---|
| Directed reconnect check | Calls the existing scoped action for one selected BSSID and client, then observes and assesses the result. | Existing capability; first Actions implementation target. |
| Broadcast reconnect check | Same flow with an explicit all-clients choice and stronger scope/collateral review. | Existing capability; explicit opt-in only. |
| Passive transition watch | Observes a selected radio/client context and reports any association/roam evidence seen by the sensor. | Build on current sensor data; report confidence and observation limits. |
| Sequence builder | Browse available Arsenal tools, add steps, configure their parameters, and order them. Optionally ask AI for a draft, then edit it. Saving produces a Playbook that can be reviewed and run from Actions or the existing Engagements library. | Follow-on; saving and running are separate choices. |

An evil-twin transition assessment is a later, controlled-lab workflow. The safe initial design is to
observe whether a designated test client associates with an operator-provided test AP, without
collecting credentials. Heimdallr must report the observed client-to-BSSID transition with timestamps
and confidence; it must not treat the triggering action as proof of association.

## Arsenal relationship

- Reuse the existing Arsenal's detected-tool catalog, playbook schema, step editor, and AI drafting
  path where Ragnar exposes them; avoid duplicating a second tool registry in Heimdallr.
- The prepared live view reads detected tools from `/api/edition` and reads the Engagement action
  catalog plus built-in/user Playbooks from `/api/ulfberht/playbooks`.
- Make the sequence builder usable without AI: select from detected tools, add/configure steps, and
  reorder them. AI is an optional way to draft the same editable sequence, not a separate execution
  path.
- Saving creates a named Playbook in the existing library. Saving never starts a run; the operator
  separately chooses to review and run it.
- Provide the selected wireless context to the builder (`iface`, `bssid`, `channel`, and exactly one
  of `client` or `broadcast`). Generated steps must explicitly consume the values they need.
- Keep layer-3 tools separate from radio scope. Nmap and similar tools require an explicit IP/host
  scope; a BSSID or client MAC is not an IP target.
- Present the generated plan and exact step scopes before execution. The AI drafts; the operator
  reviews and starts.
- Expose the **Directed reconnect check** as a typed Heimdallr action/step rather than relying on an
  arbitrary shell command or assuming the general playbook allowlist includes `aireplay-ng`.

## Interface handling

The UI should describe the selected **adapter** separately from the **interface used by the action**.
For example, `wlan1` may be a managed adapter; preparing it can create or select a monitor interface
such as `wlan1mon`. Names vary by system and driver. The runtime should enumerate current interfaces,
validate the selected PHY/mode, make any required transition, and restore state even after an error or
cancellation. If preparation fails, stop before the action and show the reason.

## Phasing

1. Add the Actions tab shell and target-context handoff; implement the interface picker/validation.
2. **Live PoC slice:** connect the directed reconnect check and explicit broadcast option to the existing
   `ops engage` orchestrator. The first web-runner path uses automatic mode, finite counts, interface
   preparation/restoration, sensor assessment, and a published result.
3. Add passive transition observation and correlate events with each run; make coverage limits visible.
4. Reuse Arsenal's tool catalog for manual sequence composition, parameter editing, ordering, and
   saving as a Playbook. Add optional AI drafting into that same editor, with explicit context
   placeholders and a review gate.
5. Consider broader composed workflows, including controlled-lab rogue-AP transition observation,
   only after transition evidence is dependable. Multi-radio execution remains phase 4a; a second
   sensor remains phase 4b.

## Concept artifact

See [the Actions tab prototype](mockups/heimdallr-actions.html). It includes working local interactions
for switching views, filtering/adding sample tools, reordering/removing steps, inserting a sample AI
draft, and previewing a save or run review. It uses sample data and has no connection to Ragnar or the
radio; the tool catalog and parameters are illustrative.

## Prepared Ulfberht integration

The browser code is in `integration/ulfberht-heimdallr-actions.js`. It adds an Actions tab with a
scope review, a Sequence Builder, and the first scoped **Directed reconnect check**. It reads the live
Arsenal and Engagement catalogs, previews tool-generated steps, loads existing playbooks as editable
copies, supports action-step additions, and saves validated drafts through Ragnar's playbook endpoint.
The reconnect check reuses `heimdallr_ops.engage.run_engagement`; the UI gets an interface list, shows
the exact SSID/BSSID/client scope and parameters for confirmation, then displays the saved verdict and
refreshes Target Intel. The web PoC uses automatic mode with a finite count. A broadcast run must be
explicitly selected. The selected BSSID remains the only radio run target; sibling radios are context
only until multi-radio execution is implemented. Saving a playbook never starts a run.

The privileged bridge is `bridge/heimdallr_ops/web_runner.py`. The installer copies the package into a
root-owned location and grants the `ragnar` account one no-argument sudo command for that runner. The
runner accepts only JSON operations for interface listing, preview, and the bounded scoped action; it
does not accept shell commands or arbitrary paths. It validates that the BSSID/channel are in the
current bridge AP inventory, accepts only an available managed/monitor interface, caps the finite
count at 128, bounds dwell to 5–180 seconds, and serializes runs with a lock. It writes records to the
Ragnar OS-Ulfbehrt checkout's engagement directory and republishes Target Intel after a completed run.
The confirmation shows when the AP and selected client were last observed, with an advisory warning
for observations older than five minutes; freshness never blocks an explicit operator choice and
does not establish current client association.

The Recon handoff advances to Target Intel; the Target Intel handoff advances to Actions. The Arsenal
renderer normalizes the object records returned by `/api/edition` and uses each record's binary name
when building a Playbook.

After pulling the Heimdallr integration repository on the Ragnar OS-Ulfbehrt Pi, install the markup and browser script with:

```bash
cd ~/heimdallr-red
sudo python3 integration/install_ulfberht_actions.py
sudo systemctl restart ragnar
```

The installer requires the existing Heimdallr Recon / Target Intel tab and route, checks its insertion
anchors, validates its sudoers entry with `visudo`, and creates timestamped backups before editing. In
Ragnar, open **Ragnar Mesh → Heimdallr → Actions**. A successful catalog load confirms that the live
catalog endpoints respond. A directed reconnect check is an active radio operation; the UI requires a
separate review/confirmation before firing, and a completed result should appear in Target Intel.
