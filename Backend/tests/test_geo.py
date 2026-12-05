import pytest

import geo


@pytest.fixture(autouse=True)
def _clear_cache():
    geo.lookup_ip.cache_clear()
    yield
    geo.lookup_ip.cache_clear()


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def _fail_if_called(*args, **kwargs):
    raise AssertionError("no network call expected for private/invalid IPs")


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.1.2.3", "192.168.0.10", "172.16.5.4", "169.254.1.1",
    "::1", "fe80::1", "", None, "not-an-ip",
])
def test_is_private_ip_true(ip):
    assert geo.is_private_ip(ip)


@pytest.mark.parametrize("ip", ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"])
def test_is_private_ip_false(ip):
    assert not geo.is_private_ip(ip)


def test_lookup_private_ip_skips_network(monkeypatch):
    monkeypatch.setattr(geo.requests, "get", _fail_if_called)
    result = geo.lookup_ip("192.168.1.5")
    assert result["is_private"] is True
    assert result["label"] == "Local / Private"
    assert result["lat"] is None


def test_lookup_public_ip_success(monkeypatch):
    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: _Resp({
        "status": "success", "country": "Australia", "countryCode": "AU",
        "regionName": "Queensland", "city": "Brisbane", "lat": -27.4, "lon": 153.0,
    }))
    result = geo.lookup_ip("1.1.1.1")
    assert result["label"] == "Brisbane, Australia"
    assert result["country_code"] == "AU"
    assert (result["lat"], result["lon"]) == (-27.4, 153.0)
    assert result["is_private"] is False


def test_lookup_public_ip_api_failure_falls_back(monkeypatch):
    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: _Resp({"status": "fail"}))
    result = geo.lookup_ip("8.8.8.8")
    assert result["label"] == "Unknown"
    assert result["is_private"] is False


def test_lookup_public_ip_network_error_falls_back(monkeypatch):
    def boom(*a, **k):
        raise geo.requests.ConnectionError("offline")
    monkeypatch.setattr(geo.requests, "get", boom)
    assert geo.lookup_ip("8.8.4.4")["label"] == "Unknown"


def test_lookup_ip_is_cached(monkeypatch):
    calls = []

    def fake_get(*a, **k):
        calls.append(a)
        return _Resp({"status": "success", "country": "X"})
    monkeypatch.setattr(geo.requests, "get", fake_get)
    geo.lookup_ip("9.9.9.9")
    geo.lookup_ip("9.9.9.9")
    assert len(calls) == 1


def test_lookup_ips_dedupes_and_caps(monkeypatch):
    monkeypatch.setattr(geo.requests, "get", _fail_if_called)
    ips = ["10.0.0.1", "10.0.0.1", "", "10.0.0.2", "10.0.0.3", "10.0.0.4"]
    result = geo.lookup_ips(ips, limit=3)
    assert list(result) == ["10.0.0.1", "10.0.0.2", "10.0.0.3"]
