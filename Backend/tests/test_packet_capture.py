from types import SimpleNamespace

import pytest

import packet_capture
from packet_capture import resolve_interface


@pytest.fixture
def fake_ifaces(monkeypatch):
    ifaces = {
        r"\Device\NPF_Loopback": SimpleNamespace(name="Npcap Loopback Adapter", network_name=None),
        r"\Device\NPF_{AAAA}": SimpleNamespace(name="Wi-Fi", network_name="WLAN"),
        r"\Device\NPF_{BBBB}": SimpleNamespace(name="Ethernet", network_name="Ethernet 2"),
    }
    monkeypatch.setattr(packet_capture, "IFACES", ifaces)
    return ifaces


@pytest.mark.parametrize("name", ["Loopback", "loopback", "Npcap Loopback Adapter",
                                  "Loopback Pseudo-Interface 1"])
def test_loopback_aliases_resolve_to_npcap_device(fake_ifaces, name):
    assert resolve_interface(name) == r"\Device\NPF_Loopback"


def test_missing_loopback_raises(monkeypatch):
    monkeypatch.setattr(packet_capture, "IFACES", {
        "eth0": SimpleNamespace(name="eth0", network_name=None),
    })
    with pytest.raises(ValueError, match="loopback"):
        resolve_interface("Loopback")


def test_dashboard_label_with_ip_suffix_is_stripped(fake_ifaces):
    assert resolve_interface("Wi-Fi (192.168.1.3)") == r"\Device\NPF_{AAAA}"


def test_resolves_by_device_key_name_or_network_name(fake_ifaces):
    assert resolve_interface(r"\Device\NPF_{BBBB}") == r"\Device\NPF_{BBBB}"
    assert resolve_interface("Ethernet") == r"\Device\NPF_{BBBB}"
    assert resolve_interface("WLAN") == r"\Device\NPF_{AAAA}"


def test_unknown_interface_passes_through(fake_ifaces):
    assert resolve_interface("eth7") == "eth7"


def test_empty_falls_back_to_configured_default(fake_ifaces, monkeypatch):
    monkeypatch.setattr(packet_capture.settings, "CAPTURE_INTERFACE", "Ethernet")
    assert resolve_interface("") == r"\Device\NPF_{BBBB}"
    assert resolve_interface(None) == r"\Device\NPF_{BBBB}"


def test_interface_list_uses_friendly_name_when_network_name_is_a_device_path(monkeypatch):
    # Newer Scapy on Windows puts the \Device\NPF_{...} path in network_name.
    monkeypatch.setattr(packet_capture, "IFACES", {
        r"\Device\NPF_Loopback": SimpleNamespace(
            name="Loopback Pseudo-Interface 1", network_name=r"\Device\NPF_Loopback", ip="127.0.0.1"),
        r"\Device\NPF_{AAAA}": SimpleNamespace(
            name="Wi-Fi", network_name=r"\Device\NPF_{AAAA}", ip="192.168.1.34"),
        r"\Device\NPF_{BBBB}": SimpleNamespace(
            name="Ethernet", network_name=r"\Device\NPF_{BBBB}", ip="169.254.136.133"),
    })
    names = packet_capture.PacketCapture().get_interfaces()
    assert names == ["Loopback (127.0.0.1)", "Wi-Fi (192.168.1.34)"]
    assert resolve_interface(names[1]) == r"\Device\NPF_{AAAA}"
