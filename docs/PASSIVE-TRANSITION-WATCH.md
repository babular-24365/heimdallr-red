# Passive Transition Watch: initial design

## Existing evidence

The Red Bridge already writes `/var/lib/heimdallr/timeline.json`. Each client has a bounded, seven-day event history (up to 40 events per device, with an overall 300-device cap). Events include timestamped `join`, `roam`, `kicked`, `left`, and handshake states. A `roam` records the prior BSSID in `from`; events may also include channel and RSSI. The Recon inventory separately exposes the latest observed client/AP snapshot.

This is enough to prototype a read-only transition view without firmware changes or new radio activity. A `join` following a different AP is not automatically proof of a roam; the Bridge only labels `roam` when it receives a reassociation record and has a prior AP. Channel hopping means missing events are expected.

## Target Intel view

Place a collapsible **Passive Transition Watch** panel in Target Intel, where client observations and engagement history are already reviewed. It should show recent client transitions with time, client identity when known, prior and next BSSID/SSID, channel, and available signal details. Filters should allow a client, AP, or SSID search and a time window. Empty results should distinguish “no transition recorded” from “history unavailable or expired.”

Each row should use evidence labels such as **roam observed**, **new AP observed**, or **disconnect observed**. Do not infer a successful association from a deauth/disassoc event, and do not interpret a gap as a confirmed disconnect. State that the sensor hops channels and observations can be incomplete.

## Implementation boundary

- **Bridge:** no change initially; use the existing timeline records and retention limits.
- **API/view adapter:** read the timeline file safely, validate/normalize records, and return only the bounded event window needed by the page.
- **Target Intel API/view:** expose the bounded transition timeline beside the published target and client history, and render explicit evidence/coverage wording. Keep links from a transition to its known AP and client records.
- **Start Fresh:** the existing reset already clears the timeline; confirm this remains reflected in the panel after refresh.
- **Firmware:** no change planned.

Before implementation, confirm whether a client’s reassociation record always provides enough SSID/AP context for friendly names, and whether the current seven-day/40-event limits suit the desired view. Any increase to event retention should be a separate Bridge resource decision.
