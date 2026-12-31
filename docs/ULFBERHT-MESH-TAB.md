# Heimdallr tab for Ragnar OS-Ulfbehrt

The current catalog release is Heimdallr patch **0.1.60**, built against Ragnar
`df8fce0d026485f38211ca288ba75f6c995ba193`. It retains Bridge 0.24.1 and
firmware 0.7.1. The patch includes a browser syntax correction for Transition Watch.
The catalog records the source revision and checksum for each release. Check the
Heimdallr software card for readiness on the installed Ragnar checkout.

## Observed test Pi update

The supplied Settings screenshot showed Ragnar `57c4613`, Heimdallr patch `0.1.60`,
Bridge `0.24.1`, and sensor firmware `0.7.1`. All three update cards showed **Up to date**.
The Ragnar update log reported that patch compatibility preflight passed, the new patch
applied, touched Python files compiled, post-update tasks completed, and Ragnar restarted
and was active. The Heimdallr log also reported an active, stable Ragnar service.

This observation records the test Pi result. The 0.1.60 catalog source revision remains
`df8fce0`; the screenshot alone does not establish the full commit ID for `57c4613` or
publish a separate patch for that revision.

## Ragnar 42cf0ef update

Upstream `main` was verified at `42cf0efa19b54b84d5d4e26862f8a538f32082a1` (merge #1192).
The published Heimdallr 0.1.60 patch passed `git apply --check` against that revision.
The test Pi showed Ragnar `42cf0ef`, patch `0.1.60`, Bridge `0.24.1`, and firmware
`0.7.1` as **Up to date**. Its Ragnar log reported a successful compatibility preflight,
patch application, Python compilation, post-update tasks, and an active, stable service
after restart. The patch catalog retains `df8fce0` as its source revision.

## Ragnar ad076fa update

Upstream `main` was verified at `ad076fa28626b8bd7c01778c7e4045032ff02f2a` (merge #1193).
The published Heimdallr 0.1.60 patch passed `git apply --check` against that revision.
The test Pi showed Ragnar `ad076fa`, patch `0.1.60`, Bridge `0.24.1`, and firmware
`0.7.1` as **Up to date**. The Ragnar update log reported a successful patch preflight,
application, Python compilation, post-update tasks, and an active, stable service after
restart. The catalog retains `df8fce0` as the patch source revision.

## Ragnar ccff587 update

Upstream `main` was verified at `ccff5877df25b8c2b400df881abbaee9dfaa28d1` (merge #1196).
The published Heimdallr 0.1.60 patch passed `git apply --check` against that revision.
The test Pi showed Ragnar `ccff587`, patch `0.1.60`, Bridge `0.24.1`, and firmware
`0.7.1` as **Up to date**. The Ragnar update log reported a successful patch preflight,
application, Python compilation, post-update tasks, and an active, stable service after
restart. The catalog retains `df8fce0` as the patch source revision.

## Ragnar 8b4f4a4 update

Upstream `main` was verified at `8b4f4a4949e6177550d63c80a8f164c255f239b1` (merge #1194).
The published Heimdallr 0.1.60 patch passed `git apply --check` against that revision.
The test Pi showed Ragnar `8b4f4a4`, patch `0.1.60`, Bridge `0.24.1`, and firmware
`0.7.1` as **Up to date**. The Ragnar update log reported a successful patch preflight,
application, Python compilation, post-update tasks, and an active, stable service after
restart. The catalog retains `df8fce0` as the patch source revision.

## Ragnar 086ccc7 update

Upstream `main` was verified at `086ccc7dd983b39f43e7bc6161e3739bc0825475` (merge #1201).
The published Heimdallr 0.1.60 patch passed `git apply --check` against that revision.
The test Pi showed Ragnar `086ccc7`, patch `0.1.60`, Bridge `0.24.1`, and firmware
`0.7.1` as **Up to date**. The Ragnar update log reported a successful patch preflight,
application, Python compilation, post-update tasks, and an active, stable service after
restart. The catalog retains `df8fce0` as the patch source revision.

This integration gives Ragnar OS-Ulfbehrt a Heimdallr home under **Ragnar Mesh**, organized into **Recon**,
**Target Intel**, **Actions**, and **Settings** tabs under one shared sensor-health header. Recon shows learned AP radios and
last-observed clients. Operators can select an exact radio and client (or explicit broadcast scope),
review sibling-radio observations, and carry that selection into the existing Engagements form.
Target Intel reads Ragnar OS-Ulfbehrt's published report for per-radio history, observed outcomes, client history,
and sibling-radio context. The tab is visible only when Ragnar reports the Ragnar OS-Ulfbehrt edition.

## Settings tab

The Actions installer adds a Settings tab with status cards for the Heimdallr bridge, shared sensor
firmware, and Ragnar. Each card has its own **Check for Updates** control and readiness feedback; these
controls refresh Heimdallr's shared read-only release manifest, which supplies the version data used by
the card-specific readiness checks. The automatic-check control updates the Bridge's six-hour check
preference. The Ragnar card checks the
installed branch against its HTTPS GitHub origin and shows the latest revision; this read-only check
does not establish Heimdallr patch compatibility or update readiness. The card reads Ragnar's upstream
result from Heimdallr's saved update status; the Bridge update service performs that network check
outside the Ragnar web request.

The Heimdallr software readiness check fetches the current Ulfbehrt release
revision and reads its catalog and checksum-verified patches into a temporary
snapshot. It leaves the working checkout and installed services unchanged.
The confirmed update advances the checkout to the checked revision before
refreshing the runner and applying any required updates.

The Settings tab can install sensor firmware through Heimdallr's firmware-only updater when its
readiness checks pass. It asks for confirmation, then shows the updater's progress and result. That
path backs up the current firmware, verifies the downloaded image and flash, and checks that the
sensor reconnects. The sensor is not monitoring Wi-Fi during the update.

The Heimdallr software card has a separate, explicit-confirmation update path for the Bridge and
the versioned Ulfbehrt Heimdallr integration patch. The patch version is independent of the Ragnar
revision. Readiness verifies the Bridge source checkout and release, identifies the installed patch
from its applied contents, and checks that the selected patch applies to the installed Ragnar tree.
The worker uses Heimdallr's recorded source checkout and the Heimdallr patch catalog; it never calls
Ragnar OS's standard patch updater. It backs up the Bridge, updates the Bridge, swaps the integration
patch only when its version changes, compiles patched Python, restarts the services, and waits for
health checks. Failure triggers restoration of the previous Bridge and patch. A clean source checkout
and a fresh successful release check are required.

## Publishing integration changes

For WebUI changes, update the integration JavaScript and installer as needed,
then publish a new cumulative `.patch` against the supported Ragnar base.
Preserve previously published patches and their checksums. Add the new patch
version, source revision, path and SHA-256 to the patch catalog. Verify
`git apply --check` against the recorded base and run CI before release.
The Heimdallr software card can then install the reviewed patch through its
normal confirmation flow. Changes to the host-side runner also require the
integration runner to be refreshed.

Ragnar also has a Ragnar OS-Ulfbehrt update path in
Settings. It only offers an update when the Bridge has a fresh release check, an exact Ragnar
revision has a catalogued Heimdallr patch for Ragnar OS-Ulfbehrt that passes Git's reverse-check, the index has no staged changes,
upstream changes do not overlap unrelated local edits, and both old-patch removal and new-patch
application pass Git checks. After explicit confirmation, a transient systemd worker removes the Ragnar OS-Ulfbehrt
patch, fast-forwards Ragnar, applies the matching Heimdallr patch, and checks patched Python. It then
runs Ragnar's `scripts/post_update.sh --repo <checkout> --no-restart`; it adds `--deps` only when the reviewed
upstream changes include `requirements.txt`. Post-update failures are reported as warnings, consistent with
Ragnar OS's updater, while the worker restarts Ragnar and verifies that the service remains active. If the
update or health check fails, it attempts to restore the prior Ragnar revision and patch. Updates for upstream
revisions without a published Heimdallr patch for Ragnar OS-Ulfbehrt remain blocked. Consult the
[patch catalog](../integration/ulfberht-ragnar-patch.json) for supported revisions. The separate **OS Packages** card
continues to manage Kali packages and is not part of this Ragnar service update path.
Continuing from Recon only prefills the form; it never starts a run.

The web app reads the bridge's existing files under `/var/lib/heimdallr` and a read-only Target Intel
snapshot at `/var/lib/heimdallr-red/target-intel.json`. Ragnar OS-Ulfbehrt's `ops report` command builds the
snapshot; Ragnar does not duplicate report calculations, control the sensor, or initiate an
engagement. AP and client rows are historical observations and must not be treated as proof of
current association. Engagement outcomes describe observed past runs and do not predict future runs.

After installing the Ragnar OS-Ulfbehrt CLI update, publish the initial snapshot from the Ragnar OS-Ulfbehrt checkout:

```bash
cd /home/kali/heimdallr-red/bridge
sudo python3 -m heimdallr_ops report --publish
```

The report command can also refresh saved outcomes before publishing with `--refresh --publish`.
Successful `ops engage` runs update the snapshot automatically. If Ragnar displays no Target Intel,
run `ops report --publish` again and check that the `ragnar` service account can read the snapshot.

## Patch and target

The manual patch instructions below describe earlier integration states. For current installations,
use the Heimdallr Settings cards and the patch catalog to check readiness before updating.

`integration/ulfberht-heimdallr-tab.patch` is the cumulative integration patch for Ragnar commit
`7beb93d96b1ea4b13fe61ef8226008fa2644293c`. Apply exactly one incremental patch, based on the Pi's
current state:

- If the Heimdallr tab is still read-only, use `integration/ulfberht-heimdallr-selection-update.patch`.
  It adds selection, the Engagements handoff, the compact scroll layout, and always-visible client-scope options.
- If the selection workflow from Ragnar OS-Ulfbehrt commit `c537166` is installed but the compact layout is not, use
  `integration/ulfberht-heimdallr-scrollable-cards.patch`.
- If the selection workflow and compact layout from Ragnar OS-Ulfbehrt commit `642c48b` are installed, use
  `integration/ulfberht-client-controls-update.patch` to keep the client-scope options visible above
  the scrolling client list.
- If the current selection view and visible client controls are installed, use
  `integration/ulfberht-target-intel-update.patch` to add the Recon / Target Intel subtabs and report
  handoff.
- If Target Intel is already installed and only the radio list scrollbar is missing, use
  `integration/ulfberht-target-intel-scrollbar.patch` instead of reapplying the feature update.

For the incremental Target Intel update, run on Ragnar OS-Ulfbehrt:

```bash
cd ~/heimdallr-red
git pull
sudo install -m 0644 integration/ulfberht-target-intel-update.patch /tmp/ulfberht-target-intel-update.patch
sudo -u ragnar git -C /home/ragnar/Ragnar apply --check /tmp/ulfberht-target-intel-update.patch &&
sudo -u ragnar git -C /home/ragnar/Ragnar apply /tmp/ulfberht-target-intel-update.patch &&
sudo systemctl restart ragnar
```

The incremental patch applies after the existing Heimdallr selection view with visible client-scope
controls. If applying to a fresh Ragnar checkout at the supported base revision, use the cumulative
`integration/ulfberht-heimdallr-tab.patch` instead; do not apply both.

For the scrollbar-only adjustment, run on Ragnar OS-Ulfbehrt:

```bash
cd ~/heimdallr-red
git pull
sudo install -m 0644 integration/ulfberht-target-intel-scrollbar.patch /tmp/ulfberht-target-intel-scrollbar.patch
sudo -u ragnar git -C /home/ragnar/Ragnar apply --check /tmp/ulfberht-target-intel-scrollbar.patch &&
sudo -u ragnar git -C /home/ragnar/Ragnar apply /tmp/ulfberht-target-intel-scrollbar.patch &&
sudo systemctl restart ragnar
```

On the Ragnar OS-Ulfbehrt Pi, pull the Heimdallr integration repository and check the Ragnar revision. It should be
`7beb93d96b1ea4b13fe61ef8226008fa2644293c`. Choose **one** patch below. Copying it to `/tmp` lets the
`ragnar` account read it without changing permissions in the Ragnar OS-Ulfbehrt checkout. For the interactive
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

## Start Fresh after moving

The Recon **Start Fresh** control asks the shared Heimdallr Bridge to clear
learned AP/client observations, PMF readiness, its timeline, and learned trust,
then request the sensor's current AP table. Recon refreshes when the Bridge
acknowledges the request. Saved engagement reports, explicit trust choices, and
device names are preserved. This is passive; it does not transmit or initiate
an active wireless scan.

## Target Intel handoff

The report JSON format remains owned by `heimdallr_ops.report.report_data`. `ops report --publish`
adds `schema_version: 1` and atomically replaces the configured snapshot (default path above). The
Ragnar endpoint is read-only and surfaces the snapshot timestamp and observation ages. Missing
snapshots produce a clear empty state with the publish command.
Recon remains usable if the report snapshot has not been created.

Target Intel can open a print-ready report for the selected radio. BSSIDs and client MAC addresses
are masked by default; the browser print dialog can save the report as a local PDF. This export is
generated in the browser and does not write files into Ragnar's Files area.

## Follow-up integration

The standalone `ops recon`, `ops engage` and `ops report` commands remain available alongside the
web workflow. The selection interaction is specified in [Heimdallr target selection flow](HEIMDALLR-SELECTION-FLOW.md)
and illustrated in [the local HTML concept](mockups/heimdallr-selection.html). Multi-radio engagement
is phase 4a. A second Xiao and multi-sensor bridge are phase 4b, to be evaluated after 4a to see whether
they improve observation of sibling-radio behavior.
