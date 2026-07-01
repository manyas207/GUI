"""Geocoding — US Census for domestic addresses, OpenStreetMap Nominatim globally."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

GEOCODER_GEOGRAPHIES_URL = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
GEOCODER_LOCATIONS_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
GEOCODER_COORDS_URL = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "Geospatial-GUI-1/1.0"

US_STATE_SUFFIX = re.compile(r",\s*([A-Z]{2})\b")

US_CENTROID_KEYS = frozenset(
    k
    for k in (
        "phoenix, az",
        "houston, tx",
        "dallas, tx",
        "miami, fl",
        "los angeles, ca",
        "atlanta, ga",
        "memphis, tn",
        "chicago, il",
        "detroit, mi",
        "baltimore, md",
        "cleveland, oh",
    )
)

CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "phoenix, az": (33.4484, -112.0740),
    "houston, tx": (29.7604, -95.3698),
    "dallas, tx": (32.7767, -96.7970),
    "miami, fl": (25.7617, -80.1918),
    "los angeles, ca": (34.0522, -118.2437),
    "atlanta, ga": (33.7490, -84.3880),
    "memphis, tn": (35.1495, -90.0490),
    "chicago, il": (41.8781, -87.6298),
    "detroit, mi": (42.3314, -83.0458),
    "baltimore, md": (39.2904, -76.6122),
    "cleveland, oh": (41.4993, -81.6944),
    "london, uk": (51.5074, -0.1278),
    "paris, france": (48.8566, 2.3522),
    "berlin, germany": (52.5200, 13.4050),
    "madrid, spain": (40.4168, -3.7038),
    "rome, italy": (41.9028, 12.4964),
    "amsterdam, netherlands": (52.3676, 4.9041),
    "tokyo, japan": (35.6762, 139.6503),
    "sydney, australia": (-33.8688, 151.2093),
    "são paulo, brazil": (-23.5505, -46.6333),
}


def _fetch_json(url: str, *, headers: dict | None = None, timeout: int = 30) -> dict:
    request = urllib.request.Request(url, headers=headers or {"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise ConnectionError(f"Geocoder unavailable: {exc}") from exc


def _looks_like_us_address(address: str) -> bool:
    lower = address.lower().strip()
    if US_STATE_SUFFIX.search(address):
        return True
    return lower in CITY_CENTROIDS and any(
        us in lower for us in (" tx", " ca", " fl", " ny", " az", " il", " oh", " md", " ga", " tn", " mi")
    )


def _geocode_via_nominatim(
    address: str,
    *,
    countrycodes: str | None = None,
    timeout: int = 30,
) -> dict:
    params: dict[str, str] = {
        "q": address,
        "format": "json",
        "limit": 1,
        "addressdetails": "1",
    }
    if countrycodes:
        params["countrycodes"] = countrycodes
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{NOMINATIM_URL}?{query}",
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            matches = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise ConnectionError(f"Nominatim geocoder unavailable: {exc}") from exc

    if not matches:
        raise ValueError("no_match")

    hit = matches[0]
    addr = hit.get("address") or {}
    return {
        "matched_address": hit.get("display_name") or address,
        "latitude": float(hit["lat"]),
        "longitude": float(hit["lon"]),
        "place_name": (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("municipality")
            or address.split(",")[0]
        ),
        "country_code": (addr.get("country_code") or "").upper(),
        "country_name": addr.get("country") or "",
        "region": "global",
        "state_fips": None,
        "county_fips": None,
        "county_name": addr.get("county") or addr.get("state") or "",
        "state_name": addr.get("state") or addr.get("region") or "",
        "state_code": "",
    }


def _geographies_from_coords(lat: float, lon: float, *, timeout: int = 30) -> dict:
    params = urllib.parse.urlencode(
        {
            "x": lon,
            "y": lat,
            "benchmark": "Public_AR_Current",
            "vintage": "Current_Current",
            "format": "json",
        }
    )
    payload = _fetch_json(f"{GEOCODER_COORDS_URL}?{params}", timeout=timeout)
    geographies = (payload.get("result") or {}).get("geographies") or {}
    counties = geographies.get("Counties") or []
    if not counties:
        raise ValueError("No county found at coordinates.")
    return geographies


def _try_census_geocode(address: str, *, timeout: int = 30) -> dict | None:
    params = urllib.parse.urlencode(
        {
            "address": address,
            "benchmark": "Public_AR_Current",
            "vintage": "Current_Current",
            "format": "json",
        }
    )
    try:
        payload = _fetch_json(f"{GEOCODER_GEOGRAPHIES_URL}?{params}", timeout=timeout)
    except ConnectionError:
        return None

    matches = (payload.get("result") or {}).get("addressMatches") or []
    if matches:
        match = matches[0]
        coords = match.get("coordinates") or {}
        geographies = match.get("geographies") or {}
        lat = float(coords.get("y", 0))
        lon = float(coords.get("x", 0))
        matched_address = match.get("matchedAddress") or address
    else:
        centroid = CITY_CENTROIDS.get(address.lower().strip())
        if not centroid:
            loc_params = urllib.parse.urlencode(
                {"address": address, "benchmark": "Public_AR_Current", "format": "json"}
            )
            try:
                loc_payload = _fetch_json(f"{GEOCODER_LOCATIONS_URL}?{loc_params}", timeout=timeout)
            except ConnectionError:
                return None
            loc_matches = (loc_payload.get("result") or {}).get("addressMatches") or []
            if not loc_matches:
                return None
            coords = loc_matches[0].get("coordinates") or {}
            lat = float(coords.get("y", 0))
            lon = float(coords.get("x", 0))
            matched_address = loc_matches[0].get("matchedAddress") or address
            try:
                geographies = _geographies_from_coords(lat, lon, timeout=timeout)
            except ValueError:
                return None
        else:
            lat, lon = centroid
            matched_address = f"{address} (city centroid)"
            try:
                geographies = _geographies_from_coords(lat, lon, timeout=timeout)
            except ValueError:
                return None

    counties = geographies.get("Counties") or []
    if not counties:
        return None

    county = counties[0]
    state_fips = str(county.get("STATE", "")).zfill(2)
    county_fips = str(county.get("COUNTY", "")).zfill(3)
    states = geographies.get("States") or []
    state_name = states[0].get("NAME", "") if states else ""

    return {
        "matched_address": matched_address,
        "latitude": lat,
        "longitude": lon,
        "place_name": matched_address.split(",")[0].strip(),
        "country_code": "US",
        "country_name": "United States",
        "region": "us",
        "state_fips": state_fips,
        "county_fips": county_fips,
        "county_name": county.get("NAME") or "",
        "state_name": state_name,
        "state_code": (states[0].get("STUSAB") if states else "") or "",
    }


def _global_from_centroid(address: str, lat: float, lon: float) -> dict:
    place = address.split(",")[0].strip()
    country = address.split(",")[-1].strip() if "," in address else ""
    return {
        "matched_address": f"{address} (city centroid)",
        "latitude": lat,
        "longitude": lon,
        "place_name": place,
        "country_code": "",
        "country_name": country,
        "region": "global",
        "state_fips": None,
        "county_fips": None,
        "county_name": country,
        "state_name": country,
        "state_code": "",
    }


def _us_from_centroid_and_census(address: str, lat: float, lon: float, *, timeout: int) -> dict | None:
    try:
        geographies = _geographies_from_coords(lat, lon, timeout=timeout)
    except ValueError:
        return None
    counties = geographies.get("Counties") or []
    if not counties:
        return None
    county = counties[0]
    states = geographies.get("States") or []
    return {
        "matched_address": f"{address} (city centroid)",
        "latitude": lat,
        "longitude": lon,
        "place_name": address.split(",")[0].strip(),
        "country_code": "US",
        "country_name": "United States",
        "region": "us",
        "state_fips": str(county.get("STATE", "")).zfill(2),
        "county_fips": str(county.get("COUNTY", "")).zfill(3),
        "county_name": county.get("NAME") or "",
        "state_name": states[0].get("NAME", "") if states else "",
        "state_code": (states[0].get("STUSAB") if states else "") or "",
    }


def geocode_address(address: str, *, timeout: int = 30) -> dict:
    """Geocode any city worldwide. US addresses use Census when possible."""
    address = address.strip()
    if not address:
        raise ValueError("Address is required.")

    key = address.lower().strip()
    centroid = CITY_CENTROIDS.get(key)

    if _looks_like_us_address(address):
        census = _try_census_geocode(address, timeout=timeout)
        if census:
            return census
        if centroid:
            us = _us_from_centroid_and_census(address, centroid[0], centroid[1], timeout=timeout)
            if us:
                return us
        # One-line Census geocoder often misses smaller cities; resolve via Nominatim + FIPS lookup.
        try:
            nom = _geocode_via_nominatim(address, countrycodes="us", timeout=timeout)
            us = _us_from_centroid_and_census(
                address, nom["latitude"], nom["longitude"], timeout=timeout
            )
            if us:
                return us
        except (ValueError, ConnectionError):
            pass
        raise ValueError(
            f"Could not geocode US address: {address!r}. "
            "Try a city and state abbreviation, e.g. \"Round Rock, TX\"."
        )

    if centroid and key not in US_CENTROID_KEYS:
        return _global_from_centroid(address, centroid[0], centroid[1])

    try:
        return _geocode_via_nominatim(address, timeout=timeout)
    except (ValueError, ConnectionError):
        if centroid:
            if key in US_CENTROID_KEYS or _looks_like_us_address(address):
                us = _us_from_centroid_and_census(address, centroid[0], centroid[1], timeout=timeout)
                if us:
                    return us
            return _global_from_centroid(address, centroid[0], centroid[1])
        raise ValueError(
            f"Could not geocode address: {address!r}. "
            'Try a city and country, e.g. "Paris, France" or "Round Rock, TX".'
        ) from None
