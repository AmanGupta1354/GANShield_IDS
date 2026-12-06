import pytest

import geo


@pytest.fixture(autouse=True)
def _clear_cache(monkeypatch):
    # Start every test with no site configured, whatever Backend/.env says.
    monkeypatch.setattr(geo.settings, "SITE_LAT", None)
    monkeypatch.setattr(geo.settings, "SITE_LON", None)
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


# ── Provider selection ─────────────────────────────────────────────────────────

import sys  # noqa: E402
import types  # noqa: E402
from types import SimpleNamespace  # noqa: E402


def _fake_geoip2(monkeypatch, opened):
    record = SimpleNamespace(
        city=SimpleNamespace(name="Sydney"),
        country=SimpleNamespace(name="Australia", iso_code="AU"),
        subdivisions=SimpleNamespace(most_specific=SimpleNamespace(name="New South Wales")),
        location=SimpleNamespace(latitude=-33.9, longitude=151.2),
    )

    class Reader:
        def __init__(self, path):
            opened.append(path)

        def city(self, ip):
            return record

    database = types.ModuleType("geoip2.database")
    database.Reader = Reader
    package = types.ModuleType("geoip2")
    package.database = database
    monkeypatch.setitem(sys.modules, "geoip2", package)
    monkeypatch.setitem(sys.modules, "geoip2.database", database)
    monkeypatch.setattr(geo, "_maxmind_reader", None)


def test_provider_none_never_calls_network(monkeypatch):
    monkeypatch.setattr(geo.settings, "GEO_PROVIDER", "none")
    monkeypatch.setattr(geo.requests, "get", _fail_if_called)
    assert geo.lookup_ip("8.8.8.8")["label"] == "Unknown"


def test_maxmind_provider_reads_local_database(monkeypatch):
    opened = []
    _fake_geoip2(monkeypatch, opened)
    monkeypatch.setattr(geo.settings, "GEO_PROVIDER", "maxmind")
    monkeypatch.setattr(geo.settings, "GEOIP_DB_PATH", "/data/GeoLite2-City.mmdb")
    monkeypatch.setattr(geo.requests, "get", _fail_if_called)

    result = geo.lookup_ip("1.1.1.1")
    geo.lookup_ip.cache_clear()
    geo.lookup_ip("1.0.0.1")

    assert result["label"] == "Sydney, Australia"
    assert result["country_code"] == "AU" and result["region"] == "New South Wales"
    assert (result["lat"], result["lon"]) == (-33.9, 151.2)
    assert opened == ["/data/GeoLite2-City.mmdb"]  # reader opened once, then reused


def test_maxmind_without_db_path_falls_back_to_unknown(monkeypatch):
    _fake_geoip2(monkeypatch, [])
    monkeypatch.setattr(geo.settings, "GEO_PROVIDER", "maxmind")
    monkeypatch.setattr(geo.settings, "GEOIP_DB_PATH", "")
    assert geo.lookup_ip("1.1.1.1")["label"] == "Unknown"


def _set_site(monkeypatch, lat=19.1075, lon=72.8373):
    monkeypatch.setattr(geo.settings, "SITE_NAME", "Test College")
    monkeypatch.setattr(geo.settings, "SITE_CITY", "Mumbai")
    monkeypatch.setattr(geo.settings, "SITE_COUNTRY", "India")
    monkeypatch.setattr(geo.settings, "SITE_COUNTRY_CODE", "IN")
    monkeypatch.setattr(geo.settings, "SITE_LAT", lat)
    monkeypatch.setattr(geo.settings, "SITE_LON", lon)


@pytest.mark.parametrize("ip", ["127.0.0.1", "192.168.50.12", "10.0.0.4"])
def test_private_ip_placed_at_site(monkeypatch, ip):
    _set_site(monkeypatch)
    monkeypatch.setattr(geo.requests, "get", _fail_if_called)
    result = geo.lookup_ip(ip)
    assert result["is_private"] is True
    assert result["is_site"] is True
    assert (result["lat"], result["lon"]) == (19.1075, 72.8373)
    assert result["label"] == "Test College (local network)"
    assert result["country_code"] == "IN"


def test_site_needs_both_coordinates(monkeypatch):
    _set_site(monkeypatch, lon=None)
    result = geo.lookup_ip("192.168.1.5")
    assert result["lat"] is None
    assert result["label"] == "Local / Private"


def test_site_does_not_change_public_lookups(monkeypatch):
    _set_site(monkeypatch)
    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: _Resp({
        "status": "success", "country": "Australia", "countryCode": "AU",
        "regionName": "Queensland", "city": "Brisbane", "lat": -27.4, "lon": 153.0,
    }))
    result = geo.lookup_ip("1.1.1.1")
    assert result["label"] == "Brisbane, Australia"
    assert "is_site" not in result
