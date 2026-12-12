# Heimdallr target selection flow

**Status:** Staged workflow: Recon selects a radio, Target Intel selects a last-observed client, and Actions reviews the scoped task. Inventory lists scroll independently within the viewport.

## Purpose

Make passive discovery the starting point for an engagement. The operator reviews observed radios in Recon, selects the intended radio, reviews its observed clients in Target Intel, then carries the selected radio/client scope into Actions. Actions can prepare a sequence or pass context into Engagements; saving a sequence does not run it.

## Page layout

- Keep the bridge and sensor health tiles at the top of the Heimdallr page.
- Keep **Access points** in Recon and show the selected radio's **Clients** card in Target Intel.
- Keep a compact selection summary visible at the bottom while the operator reviews the inventory.
- Bound the Access points and Clients cards to the viewport and scroll their contents independently, keeping the card headings and bottom selection summary in view.
- Keep the sibling-radio and broadcast controls above the scrolling client rows so they remain visible without scrolling through the full client list.
- Use the tab order **Recon → Target Intel → Actions**. Recon requires only a radio selection; Target Intel requires a client or explicit broadcast selection before continuing.
- Keep saved engagement history within Target Intel, below the client-selection area.

## Access point selection

- Group the display by SSID to make repeated radios easier to review. This is a presentation grouping only: it must not hide, filter, or reject any observed SSID or BSSID.
- Expand a group to show every observed radio as a separately selectable row.
- Show the identifying and useful observed details for each radio: BSSID, band, channel, security, PMF, signal strength, and last-heard age.
- Select a radio by clicking its row or its radio control. The selected row is visually distinct and becomes the context for the Clients card.
- Provide **Include other observed radios with this SSID**, off by default. When selected, show the full radio scope in the summary, including each BSSID and channel.

## Client selection in Target Intel

- Filter the Clients card to the selected radio. If the sibling-radio option is enabled, show observations from those radios as well.
- Deduplicate client entries by MAC within the displayed scope. Include the observed AP/BSSID, channel, and last-seen age so the operator can distinguish where the record came from.
- Treat client data as last-observed history, never as proof of current association. Show a clear empty state when there are no client observations for the selected scope.
- Let the operator select one client by clicking its row or radio control.
- Provide a separate **Broadcast client** checkbox, off by default. It is mutually exclusive with a specific client selection and must be described as applying to all clients in the selected radio scope.

## Scope summary and handoff

Keep these fields visible in the summary:

- SSID as observed
- selected BSSID and channel, or every included BSSID/channel when sibling radios are selected
- selected client MAC or **Broadcast**

The Recon handoff opens Target Intel after a radio is chosen. The Target Intel handoff opens Actions after a client or explicit broadcast scope is chosen. Actions can then open the existing Engagements workflow with the supported selection prefilled. No handoff starts a run directly.

The current `ops engage` command and Ulfberht wireless form accept one BSSID per engagement. Sibling radios can be included to review their client observations, but the handoff names the selected BSSID as the sole run target and lists sibling radios as reference context. It must never silently broaden a single-radio run. Multi-radio execution remains a later feature and should report each radio separately.

The client MAC and broadcast choice are carried into the Ulfberht form as context. The engine exposes `{client}` and `{broadcast}` placeholders to playbook steps; existing playbooks do not consume client scope unless a step explicitly uses a placeholder. The informed confirmation states this limitation and names the selected SSID, BSSID, channel, client scope, playbook, and active-assessment setting.

## Interaction details

- Clicking an SSID header expands or collapses its radio rows; it does not select every radio.
- Changing the selected radio updates the client list and clears a client selection that falls outside the new scope.
- Enabling sibling radios expands the client list to the same-SSID radio family. Disabling it returns to the exact selected radio and clears any now-out-of-scope client selection.
- Enabling broadcast clears the specific client selection. Disabling broadcast returns the operator to choosing one observed client.
- Keep keyboard focus visible and make radio rows, checkboxes, and expand/collapse controls usable without a mouse.

## Delivery sequence

1. Completed: make the two inventory cards selectable and linked; preserve passive-only discovery and a deliberate handoff into Engagements.
2. Next: bring target-report context and Overwatch results into the Heimdallr/Engagements/Reports workflow.
3. **Phase 4a:** add explicit multi-radio engagement support with a separate outcome for each selected BSSID.
4. **Phase 4b:** evaluate a second Xiao and multi-sensor bridge after 4a, if a second receiver improves observation across sibling radios.
