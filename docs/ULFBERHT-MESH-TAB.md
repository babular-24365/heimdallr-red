# Heimdallr tab for Ulfberht

This integration gives Red a Heimdallr home under **Ragnar Mesh**. The first slice is read-only:
it shows bridge and sensor health, learned AP radios, and last-observed clients. The tab is visible
only when Ragnar reports the Ulfberht edition. It refreshes while open and links to Engagements.

The web app reads the bridge's existing files under `/var/lib/heimdallr`. It does not control the
sensor or initiate an engagement. AP and client rows are historical passive observations and must
not be treated as proof of current association.

## Patch and target

`integration/ulfberht-heimdallr-tab.patch` applies to Ragnar commit
`1a451938410c97d3674aa7c41322868ff11ff828`, the commit reported by the Red Pi during implementation.
It adds the Mesh subview, a Ulfberht-gated read-only API, and the tab's renderer. It contains only the
tab-specific changes.

On the Ulfberht Pi, pull Heimdallr-Red, then in the Ragnar checkout run:

```bash
git rev-parse HEAD
git apply --check ~/heimdallr-red/integration/ulfberht-heimdallr-tab.patch
git apply ~/heimdallr-red/integration/ulfberht-heimdallr-tab.patch
sudo systemctl restart ragnar
```

The first command should report the target commit above. If the checkout has advanced, stop before
applying; the patch needs to be rebased against that Ragnar version. The preflight also refuses to
apply over conflicting local edits.

After Ragnar restarts, open **Ragnar Mesh → Heimdallr**. If it reports no bridge data, check that the
Ragnar service can read the bridge's status, AP and client files.

## Follow-up integration

The standalone `ops recon`, `ops engage` and `ops report` commands remain the source for Red's
workflow. Later UI steps can add target selection from the passive inventory, engagement context,
and target reports. The second sensor and multi-sensor bridge remain deferred.
