# Heimdallr target selection flow

**Status:** Design direction approved; visual concept available in `docs/mockups/heimdallr-selection.html` and `docs/mockups/heimdallr-selection.svg`.

## Purpose

Make passive discovery the starting point for an engagement. The operator reviews observed radios, selects the intended radio and client scope, then carries that selection into the existing Engagements workflow. The Heimdallr page remains the discovery home; it does not fire actions itself.

## Page layout

- Keep the bridge and sensor health tiles at the top of the Heimdallr page.
- Turn the existing **Access points** and **Clients** cards into a linked selection surface. Do not add a separate selection card.
- Keep a compact selection summary visible at the bottom while the operator reviews the inventory.
- Keep the Engagements workflow as the place to review and confirm an action.

## Access point selection

- Group the display by SSID to make repeated radios easier to review. This is a presentation grouping only: it must not hide, filter, or reject any observed SSID or BSSID.
- Expand a group to show every observed radio as a separately selectable row.
- Show the identifying and useful observed details for each radio: BSSID, band, channel, security, PMF, signal strength, and last-heard age.
- Select a radio by clicking its row or its radio control. The selected row is visually distinct and becomes the context for the Clients card.
- Provide **Include other observed radios with this SSID**, off by default. When selected, show the full radio scope in the summary, including each BSSID and channel.

## Client selection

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

The Continue action opens the existing Engagements workflow with the supported selection prefilled. It must not run an action directly. The existing informed confirmation remains in place.

The current `ops engage` command accepts one BSSID per engagement. Until multi-radio execution is implemented, selecting sibling radios is discovery and planning context; the handoff must clearly require one radio for a single engagement. It must never silently broaden a single-radio command. A future multi-radio playbook can consume the expanded scope and should report the outcome for each radio separately.

## Interaction details

- Clicking an SSID header expands or collapses its radio rows; it does not select every radio.
- Changing the selected radio updates the client list and clears a client selection that falls outside the new scope.
- Enabling sibling radios expands the client list to the same-SSID radio family. Disabling it returns to the exact selected radio and clears any now-out-of-scope client selection.
- Enabling broadcast clears the specific client selection. Disabling broadcast returns the operator to choosing one observed client.
- Keep keyboard focus visible and make radio rows, checkboxes, and expand/collapse controls usable without a mouse.

## Delivery sequence

1. Make the two existing inventory cards selectable and linked; preserve passive-only behavior and the current single-radio engagement handoff.
2. Add multi-radio playbook support with per-radio results, then enable the expanded radio scope for that workflow.
3. Add report and target-intelligence context to the same page as those workflows become available.
