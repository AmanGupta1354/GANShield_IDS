import ipaddress
import logging
from functools import lru_cache
from typing import Any, Dict, Optional

import requests

from config import settings

logger = logging.getLogger(__name__)

FIELDS = "status,message,country,countryCode,regionName,city,lat,lon,query"


def is_private_ip(ip: Optional[str]) -> bool:
    if not ip:
        return True
    try:
        addr = ipaddress.ip_address(ip.strip())
        return addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
    except ValueError:
        return True


def _result(ip: str, is_private: bool, label: str, **fields) -> Dict[str, Any]:
    base = {
        "ip": ip, "country": None, "country_code": None, "region": None,
        "city": None, "lat": None, "lon": None,
    }
    base.update(fields)
    base["is_private"] = is_private
    base["label"] = label
    return base


def _place_label(city: Optional[str], country: Optional[str]) -> str:
    return ", ".join(p for p in [city, country] if p) or "Unknown"


def _lookup_ip_api(ip: str) -> Optional[Dict[str, Any]]:
    resp = requests.get(f"http://ip-api.com/json/{ip}", params={"fields": FIELDS}, timeout=4)
    data = resp.json()
    if data.get("status") != "success":
        return None
    city, country = data.get("city") or "", data.get("country") or ""
    return _result(
        ip, False, _place_label(city, country), country=country,
        country_code=data.get("countryCode"), region=data.get("regionName"),
        city=city, lat=data.get("lat"), lon=data.get("lon"),
    )


_maxmind_reader = None


def _get_maxmind_reader():
    global _maxmind_reader
    if _maxmind_reader is None:
        import geoip2.database  # optional dependency, only for GEO_PROVIDER=maxmind
        if not settings.GEOIP_DB_PATH:
            raise RuntimeError("GEO_PROVIDER=maxmind needs GEOIP_DB_PATH")
        _maxmind_reader = geoip2.database.Reader(settings.GEOIP_DB_PATH)
    return _maxmind_reader


def _lookup_maxmind(ip: str) -> Optional[Dict[str, Any]]:
    rec = _get_maxmind_reader().city(ip)
    city, country = rec.city.name or "", rec.country.name or ""
    region = rec.subdivisions.most_specific.name if rec.subdivisions else None
    return _result(
        ip, False, _place_label(city, country), country=country,
        country_code=rec.country.iso_code, region=region, city=city,
        lat=rec.location.latitude, lon=rec.location.longitude,
    )


_PROVIDERS = {"ip-api": _lookup_ip_api, "maxmind": _lookup_maxmind}


def _site_result(ip: str) -> Optional[Dict[str, Any]]:
    """Place a private/local address at the configured site, if there is one."""
    if settings.SITE_LAT is None or settings.SITE_LON is None:
        return None
    name = settings.SITE_NAME or _place_label(settings.SITE_CITY, settings.SITE_COUNTRY)
    return _result(
        ip, True, f"{name} (local network)", country=settings.SITE_COUNTRY or None,
        country_code=settings.SITE_COUNTRY_CODE or None, city=settings.SITE_CITY or None,
        lat=settings.SITE_LAT, lon=settings.SITE_LON, is_site=True,
    )


@lru_cache(maxsize=1024)
def lookup_ip(ip: str) -> Dict[str, Any]:
    ip = (ip or "").strip()
    if not ip or is_private_ip(ip):
        if ip and (site := _site_result(ip)):
            return site
        return _result(ip or "unknown", True, "Local / Private")

    provider = _PROVIDERS.get(settings.GEO_PROVIDER.lower())
    if provider is not None:
        try:
            found = provider(ip)
            if found:
                return found
        except Exception as exc:
            logger.warning("Geo lookup (%s) failed for %s: %s", settings.GEO_PROVIDER, ip, exc)
    return _result(ip, False, "Unknown")


def lookup_ips(ips: list[str], limit: int = 150) -> Dict[str, Dict[str, Any]]:
    unique = []
    seen = set()
    for ip in ips:
        if not ip or ip in seen:
            continue
        seen.add(ip)
        unique.append(ip)
        if len(unique) >= limit:
            break
    return {ip: lookup_ip(ip) for ip in unique}
