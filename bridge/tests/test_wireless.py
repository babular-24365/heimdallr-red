from types import SimpleNamespace

import pytest

from heimdallr_ops import wireless


def _result(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)


def test_list_and_choose_interfaces_filters_non_wireless_modes():
    calls = []

    def run(argv):
        calls.append(argv)
        return _result("""phy#1
\tInterface wlan1
\t\tifindex 4
\t\ttype managed
phy#0
\tUnnamed/non-netdev interface
\t\twdev 0x2
\t\ttype P2P-device
\tInterface p2p-dev-wlan0
\t\ttype P2P-device
\tInterface wlan0
\t\ttype managed
""")

    interfaces = wireless.list_interfaces(run)
    assert interfaces == [
        {"name": "wlan1", "type": "managed"},
        {"name": "p2p-dev-wlan0", "type": "P2P-device"},
        {"name": "wlan0", "type": "managed"},
    ]
    assert wireless.choose_adapter(interfaces, input_fn=lambda _p: "1", out=lambda *_: None) == "wlan1"
    assert calls == [["iw", "dev"]]


def test_prepare_and_restore_monitor_preserves_original_interface_state():
    calls = []
    iw_output = "Interface wlan1\n\ttype managed\n\tchannel 10 (2457 MHz)\n"

    def run(argv):
        calls.append(argv)
        if argv == ["iw", "dev"]:
            return _result(iw_output)
        if argv[:4] == ["ip", "-o", "link", "show"]:
            return _result("4: wlan1: <BROADCAST,MULTICAST,UP,LOWER_UP> state UP")
        return _result()

    state = wireless.prepare_monitor("wlan1", 157, run=run)
    assert state == wireless.InterfaceState("wlan1", "managed", True, 10, True)
    assert calls[-4:] == [
        ["ip", "link", "set", "dev", "wlan1", "down"],
        ["iw", "dev", "wlan1", "set", "type", "monitor"],
        ["ip", "link", "set", "dev", "wlan1", "up"],
        ["iw", "dev", "wlan1", "set", "channel", "157"],
    ]

    wireless.restore_monitor(state, run=run)
    assert calls[-4:] == [
        ["ip", "link", "set", "dev", "wlan1", "down"],
        ["iw", "dev", "wlan1", "set", "type", "managed"],
        ["iw", "dev", "wlan1", "set", "channel", "10"],
        ["ip", "link", "set", "dev", "wlan1", "up"],
    ]


def test_prepare_monitor_reports_unsupported_interface_type():
    def run(argv):
        if argv == ["iw", "dev"]:
            return _result("Interface p2p0\n\ttype P2P-device\n")
        if argv[:4] == ["ip", "-o", "link", "show"]:
            return _result("3: p2p0: <BROADCAST,MULTICAST> state DOWN")
        return _result()

    with pytest.raises(RuntimeError, match="only managed or monitor"):
        wireless.prepare_monitor("p2p0", 157, run=run)
