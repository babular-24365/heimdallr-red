# One-time migration to Red Bridge

Red now carries an independent Heimdallr Bridge release line. This migration
installs Red Bridge 0.24.1 and Heimdallr patch 0.1.33 on the Red Ulfberht Pi.
Afterward, the Heimdallr Settings button checks Red's `bridge/release.json`
and Red's patch catalog. The sensor firmware remains on the shared Heimdallr
release line.

Run these commands on the **Red Ulfberht Pi** from its Heimdallr Red checkout:

```bash
cd ~/heimdallr-red
git pull --ff-only
sudo bash bridge/install.sh
sudo python3 integration/install_ulfberht_actions.py
sudo systemctl restart ragnar
```

The Bridge installer copies the Red Bridge, records this Red checkout as the
one-click update source, and restarts the Bridge service. The integration
installer installs the Heimdallr tab routes, enrichment setting, and Red patch
catalog. Ragnar's restart serves the new UI and routes. These steps do not
start a wireless scan or engagement.

Confirm the migration in **Ragnar Mesh → Heimdallr → Settings**: the status
bar should show Bridge `0.24.1` and Heimdallr patch `0.1.33`. Check for updates
once; the Heimdallr software card should report current. The new persistent
unmanaged-network identity setting is in Settings. It is off by default and
does not change trust or alert classification.

For future Red Bridge and Heimdallr patch releases, use **Check for Updates**
and **Review Heimdallr update** in that card. Red's update button pulls from the
Red checkout saved under `/opt/heimdallr/source`; no recurring Bridge install
command is needed.
