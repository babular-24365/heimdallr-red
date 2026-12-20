# Heimdallr Red IEEE manufacturer lookup

Heimdallr Red packages its own offline copy of the IEEE Registration Authority MA-L, MA-M, and MA-S assignments. The Bridge API uses longest-prefix matching for globally administered BSSIDs and reports the snapshot source and date in Heimdallr. The packaged database keeps lookups independent of Ragnar's local vendor file and needs no network access at runtime.

IEEE does not assign a manufacturer from the MAC prefix when the address is locally administered. This includes many randomized client addresses. Heimdallr labels those as locally administered instead of guessing a vendor. An IEEE assignment identifies the registered organization for a prefix; it does not prove the actual device maker or model.

## Refresh the installed snapshot

In **Ragnar Mesh → Heimdallr → Settings**, use **Refresh IEEE manufacturer list**. The button downloads MA-L, MA-M, and MA-S in parallel, validates each registry and assignment, then atomically replaces the installed snapshot. If a download or validation fails, the existing snapshot stays in place. The page reports the snapshot date and source row counts. Normal Heimdallr software updates continue to include a known-good snapshot.

## Refresh a checkout snapshot for a release

From the Heimdallr Red checkout, run:

```bash
python3 integration/update_ieee_oui_snapshot.py
```

The script downloads the three current IEEE CSV files, validates their registry and prefix fields, then writes `integration/data/heimdallr_oui_snapshot.bin.gz`. It prints row counts and source CSV SHA-256 values for review. Include the refreshed binary in a Heimdallr patch release to seed new installs and provide a packaged fallback.

The released patch installs the snapshot beside the patched Ragnar view module. Heimdallr reads it locally and exposes its generated date and prefix counts in the UI. If the file is missing or invalid, unknown manufacturers remain unknown and the interface reports that the snapshot is unavailable.
