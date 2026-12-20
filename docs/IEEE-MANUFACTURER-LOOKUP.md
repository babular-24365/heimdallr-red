# Heimdallr Red IEEE manufacturer lookup

Heimdallr Red packages its own offline copy of the IEEE Registration Authority MA-L, MA-M, and MA-S assignments. The Bridge API uses longest-prefix matching for globally administered BSSIDs and reports the snapshot source and date in Heimdallr. The packaged database keeps lookups independent of Ragnar's local vendor file and needs no network access at runtime.

IEEE does not assign a manufacturer from the MAC prefix when the address is locally administered. This includes many randomized client addresses. Heimdallr labels those as locally administered instead of guessing a vendor. An IEEE assignment identifies the registered organization for a prefix; it does not prove the actual device maker or model.

## Refresh the snapshot

From the Heimdallr Red checkout, run:

```bash
python3 integration/update_ieee_oui_snapshot.py
```

The script downloads the three current IEEE CSV files, validates their registry and prefix fields, then writes `integration/data/heimdallr_oui_snapshot.bin.gz`. It prints row counts and source CSV SHA-256 values for review. The refresh is an explicit maintainer action; running it does not change a deployed Heimdallr instance. Include the refreshed binary in a new Heimdallr patch release to deploy it.

The released patch installs the snapshot beside the patched Ragnar view module. Heimdallr reads it locally and exposes its generated date and prefix counts in the UI. If the file is missing or invalid, unknown manufacturers remain unknown and the interface reports that the snapshot is unavailable.
