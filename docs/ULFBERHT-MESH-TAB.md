# Heimdallr tab for Ulfberht

This integration gives Red a Heimdallr home under **Ragnar Mesh**. The first slice is read-only:
it shows bridge and sensor health, learned AP radios, and last-observed clients. The tab is visible
only when Ragnar reports the Ulfberht edition. It refreshes while open and links to Engagements.

The web app reads the bridge's existing files under `/var/lib/heimdallr`. It does not control the
sensor or initiate an engagement. AP and client rows are historical passive observations and must
not be treated as proof of current association.

## Patch and target

`integration/ulfberht-heimdallr-tab.patch` applies to Ragnar commit
`7beb93d96b1ea4b13fe61ef8226008fa2644293c`, reported by the Red Pi after its Ragnar update. It adds
the Mesh subview, a Ulfberht-gated read-only API, and the tab's renderer. It contains only the
tab-specific changes.

On the Ulfberht Pi, pull Heimdallr-Red. Because the earlier recovery attempt may have left partial
integration edits in the Ragnar checkout, first restore only those three integration-touched tracked
files to the updated Ragnar revision. The original recovery remains in the Ragnar auto stash:

```bash
sudo -u ragnar git -C /home/ragnar/Ragnar rev-parse HEAD
sudo -u ragnar git -C /home/ragnar/Ragnar restore --source=HEAD --staged --worktree -- \
  web/index_modern.html web/scripts/ragnar_modern.js webapp_modern.py
sudo install -m 0644 \
  /home/kali/heimdallr-red/integration/ulfberht-heimdallr-tab.patch \
  /tmp/ulfberht-heimdallr-tab.patch
sudo -u ragnar git -C /home/ragnar/Ragnar apply --check /tmp/ulfberht-heimdallr-tab.patch &&
sudo -u ragnar git -C /home/ragnar/Ragnar apply /tmp/ulfberht-heimdallr-tab.patch &&
sudo systemctl restart ragnar
```

The first command should report the target commit above. Stop if it reports another revision. The
restore is limited to files from the incomplete Heimdallr recovery; it leaves other local Ragnar
changes and generated network data alone. The preflight must pass before the patch is applied.

After Ragnar restarts, open **Ragnar Mesh → Heimdallr**. If it reports no bridge data, check that the
Ragnar service can read the bridge's status, AP and client files.

## Follow-up integration

The standalone `ops recon`, `ops engage` and `ops report` commands remain the source for Red's
workflow. The selection interaction is specified in [Heimdallr target selection flow](HEIMDALLR-SELECTION-FLOW.md)
and illustrated in [the local HTML concept](mockups/heimdallr-selection.html). Later UI steps can add
target selection from the passive inventory, engagement context, and target reports. The second
sensor and multi-sensor bridge remain deferred.
