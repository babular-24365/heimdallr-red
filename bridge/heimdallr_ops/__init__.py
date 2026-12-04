"""heimdallr_ops — ops-mode bridge for Heimdallr Red.

Reinterprets the Heimdallr XIAO sensor's management-frame stream as *attack
telemetry* on the offensive (Ulfberht) edition of Ragnar, scoped to the active
engagement, instead of as threat findings.

Nothing here is implemented yet; see ../../docs/OVERWATCH.md for the design and
its phased plan. The modules are stubs that fix the shape of the work:

    edition     detect the Ulfberht edition (``/etc/ragnar-edition`` / GET /api/edition)
    engagement  learn the active engagement's id, BSSID and channel
    ops_mode    relabel the sensor stream and write the per-run overwatch sidecar
"""

__version__ = "0.0.0"  # scaffold: not yet functional
