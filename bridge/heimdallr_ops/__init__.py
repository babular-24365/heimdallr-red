"""heimdallr_ops — ops-mode bridge for Heimdallr Red.

Reinterprets the Heimdallr XIAO sensor's management-frame stream as *attack
telemetry* on the offensive (Ulfberht) edition of Ragnar, scoped to the active
engagement, instead of as threat findings.

See ../../docs/OVERWATCH.md for the design and its phased plan. Implemented so far
(phases 2–3, no upstream Ragnar change needed):

    edition     detect the Ulfberht edition (``/etc/ragnar-edition`` / GET /api/edition)
    engagement  learn the active engagement's id, BSSID and channel; name the sidecar
    ops_mode    classify + relabel the sensor stream, summarise a landed/PMF-held
                verdict, and write the per-run overwatch sidecar
    reader      drive the focus-request file; read the bridge's tagged logs into a
                verdict report (the Red side of the agreed seam)

Still to come: the live Overwatch panel (phase 4) and the report section (phase 5).

Quick start (CLI, on the Ulfberht Pi)::

    sudo python3 -m heimdallr_ops focus  --id eng-001 --bssid 02:00:00:a1:f8:8c --channel 44
    # ... run the engagement ...
    python3 -m heimdallr_ops assess      --id eng-001 --bssid 02:00:00:a1:f8:8c --channel 44
    sudo python3 -m heimdallr_ops release

Or in code::

    from heimdallr_ops.engagement import ActiveEngagement
    from heimdallr_ops import reader

    eng = ActiveEngagement.from_params("eng-001", bssid="02:00:00:a1:f8:8c", channel=44)
    reader.request_focus(eng)                     # pin the sensor
    report = reader.assess(eng)                   # verdict + true count + sidecar
    print(report["verdict"])                      # "landed" | "no-op" | "no-signal"
"""

__version__ = "0.2.0"
