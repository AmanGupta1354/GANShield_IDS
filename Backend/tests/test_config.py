"""BPF filter should scope capture to the app's own port(s) — the core of
the traffic-source change (monitor the website, not the whole NIC)."""

import pytest


def test_bpf_filter_single_port(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "MONITORED_PORTS", [8000])
    assert settings.CAPTURE_BPF_FILTER == "tcp port 8000"


def test_bpf_filter_multiple_ports(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "MONITORED_PORTS", [80, 443, 8000])
    assert settings.CAPTURE_BPF_FILTER == "tcp port 80 or tcp port 443 or tcp port 8000"


def test_bpf_filter_falls_back_to_app_port(monkeypatch):
    from config import settings
    monkeypatch.setattr(settings, "MONITORED_PORTS", [])
    monkeypatch.setattr(settings, "PORT", 9001)
    assert settings.CAPTURE_BPF_FILTER == "tcp port 9001"


def test_default_secret_key_refused_without_debug():
    from config import Settings, DEFAULT_SECRET_KEY, check_secret_key

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        check_secret_key(Settings(SECRET_KEY=DEFAULT_SECRET_KEY, DEBUG=False))


def test_default_secret_key_allowed_in_debug_and_real_key_allowed():
    from config import Settings, DEFAULT_SECRET_KEY, check_secret_key

    check_secret_key(Settings(SECRET_KEY=DEFAULT_SECRET_KEY, DEBUG=True))
    check_secret_key(Settings(SECRET_KEY="a-real-key", DEBUG=False))
