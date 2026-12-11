# Heimdallr tab for Ulfberht

This integration gives Red a Heimdallr home under **Ragnar Mesh**. It shows bridge and sensor health,
learned AP radios, and last-observed clients. Operators can select an exact radio and client (or
explicit broadcast scope), review sibling-radio observations, and carry that selection into the
existing Engagements form. The tab is visible only when Ragnar reports the Ulfberht edition and
refreshes while open. Continuing only prefills the form; it never starts a run.

The web app reads the bridge's existing files under `/var/lib/heimdallr`. It does not control the
sensor or initiate an engagement. AP and client rows are historical passive observations and must
not be treated as proof of current association.

## Patch and target

`integration/ulfberht-heimdallr-tab.patch` is the cumulative integration patch for Ragnar commit
`7beb93d96b1ea4b13fe61ef8226008fa2644293c`. Apply exactly one incremental patch, based on the Pi's
current state:

- If the Heimdallr tab is still read-only, use `integration/ulfberht-heimdallr-selection-update.patch`.
  It adds selection, the Engagements handoff, the compact scroll layout, and always-visible client-scope options.
- If the selection workflow from Red commit `c537166` is installed but the compact layout is not, use
  `integration/ulfberht-heimdallr-scrollable-cards.patch`.
- If the selection workflow and compact layout from Red commit `642c48b` are installed, use
  `integration/ulfberht-client-controls-update.patch` to keep the client-scope options visible above
  the scrolling client list.

On the Ulfberht Pi, pull Heimdallr-Red and check the Ragnar revision. It should be
`7beb93d96b1ea4b13fe61ef8226008fa2644293c`. Choose **one** patch below. Copying it to `/tmp` lets the
`ragnar` account read it without changing permissions in the Red checkout. For the interactive
selection patch, use:

```bash
sudo -u ragnar git -C /home/ragnar/Ragnar rev-parse HEAD
sudo install -m 0644 \
  /home/kali/heimdallr-red/integration/ulfberht-heimdallr-selection-update.patch \
  /tmp/ulfberht-heimdallr-selection-update.patch
sudo -u ragnar git -C /home/ragnar/Ragnar apply --check /tmp/ulfberht-heimdallr-selection-update.patch &&
sudo -u ragnar git -C /home/ragnar/Ragnar apply /tmp/ulfberht-heimdallr-selection-update.patch &&
sudo systemctl restart ragnar
```

Before applying it, confirm the Ragnar checkout is still at the supported revision and that the
original Heimdallr tab is present. The preflight must pass before the patch is applied. If this is a
clean checkout without the original tab patch, apply the cumulative patch instead.

For an already installed selection flow, substitute the matching incremental patch filename in the
`install`, `apply --check`, and `apply` commands above. Apply only the patch for the current UI state;
the selection update already includes both later layout changes.

After Ragnar restarts, open **Ragnar Mesh → Heimdallr**. If it reports no bridge data, check that the
Ragnar service can read the bridge's status, AP and client files.

The selection view groups radios by SSID for display only. The sibling-radio checkbox expands
inventory context, while the engagement remains scoped to the selected BSSID; no multi-radio action
is started. Client data remains last-observed history. The specific client MAC or explicit broadcast
scope is passed to the playbook engine as context. A playbook step must use `{client}` or
`{broadcast}` to consume it; built-in steps do not gain endpoint targeting automatically. The final
wireless confirmation lists the SSID, selected BSSID/channel, client scope, playbook, and active-phase
setting before any run starts.

The Access points and Clients cards have a viewport-bounded height. Their contents scroll independently
while the headings and selection summary remain available, so a long inventory does not push the
Engagements handoff below the page.

## Follow-up integration

The standalone `ops recon`, `ops engage` and `ops report` commands remain available alongside the
web workflow. The selection interaction is specified in [Heimdallr target selection flow](HEIMDALLR-SELECTION-FLOW.md)
and illustrated in [the local HTML concept](mockups/heimdallr-selection.html). Multi-radio engagement
is phase 4a. A second Xiao and multi-sensor bridge are phase 4b, to be evaluated after 4a to see whether
they improve observation of sibling-radio behavior.
