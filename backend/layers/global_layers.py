"""Global city analysis zones — 1 km fishnet grid centered on the city (no demographics)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point, box, mapping

from backend.core.json_util import to_json_safe

DEFAULT_RADIUS_KM = 12.0
CELL_KM = 1.0
FISHNET_SOURCE = f"{CELL_KM} km analysis grid"


def _city_cache_key(address: str) -> str:
    import hashlib

    return hashlib.sha256(address.strip().lower().encode("utf-8")).hexdigest()[:18]


def _utm_epsg(lat: float, lon: float) -> int:
    zone = int((lon + 180) / 6) + 1
    if lat >= 0:
        return 32600 + zone
    return 32700 + zone


def _fishnet_geojson(lat: float, lon: float, *, radius_km: float, cell_km: float) -> dict:
    epsg = _utm_epsg(lat, lon)
    half_m = radius_km * 1000
    cell_m = cell_km * 1000
    n = max(4, int(math.ceil((2 * half_m) / cell_m)))

    center = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(epsg)
    cx, cy = center.geometry.iloc[0].x, center.geometry.iloc[0].y

    features: list[dict] = []
    idx = 0
    for row in range(n):
        for col in range(n):
            xmin = cx - half_m + col * cell_m
            ymin = cy - half_m + row * cell_m
            cell_geom = box(xmin, ymin, xmin + cell_m, ymin + cell_m)
            cell_wgs = gpd.GeoSeries([cell_geom], crs=epsg).to_crs("EPSG:4326").iloc[0]
            geoid = f"G{idx:04d}"
            area_km2 = cell_km * cell_km
            features.append(
                {
                    "type": "Feature",
                    "geometry": mapping(cell_wgs),
                    "properties": {
                        "GEOID": geoid,
                        "acs_name": f"Grid {geoid}",
                        "population": None,
                        "median_income_usd": None,
                        "hispanic_pct": None,
                        "black_pct": None,
                        "population_density_per_km2": None,
                        "zone_area_km2": area_km2,
                    },
                }
            )
            idx += 1

    return {"type": "FeatureCollection", "features": features}


def _build_zone_geojson(lat: float, lon: float, cache_dir: Path, key: str) -> tuple[dict, str]:
    zone_path = cache_dir / "global" / f"{key}_zones.geojson"
    source_path = cache_dir / "global" / f"{key}_zone_source.txt"

    if zone_path.exists() and source_path.exists():
        source = source_path.read_text(encoding="utf-8").strip()
        if source == FISHNET_SOURCE:
            geojson = json.loads(zone_path.read_text(encoding="utf-8"))
            geojson.pop("_meta", None)
            return geojson, source

    geojson = _fishnet_geojson(lat, lon, radius_km=DEFAULT_RADIUS_KM, cell_km=CELL_KM)
    zone_path.parent.mkdir(parents=True, exist_ok=True)
    zone_path.write_text(json.dumps(geojson), encoding="utf-8")
    source_path.write_text(FISHNET_SOURCE, encoding="utf-8")
    return geojson, FISHNET_SOURCE


def load_global_city_layers(geocode: dict, address: str, *, cache_dir: Path) -> dict:
    """Build analysis zones for global cities (geometry only — used for LST zonal join)."""
    from backend.layers.orchestrator import (
        _build_map_previews,
        _ensure_vector_layer,
        _summary_stats,
        city_cache_key,
    )

    lat = float(geocode["latitude"])
    lon = float(geocode["longitude"])
    key = _city_cache_key(address)

    geojson, zone_source = _build_zone_geojson(lat, lon, cache_dir, key)

    # Replace stale OSM (or other) zone GPKGs so post_process uses the fishnet.
    gpkg_path = cache_dir / "gpkg" / f"{city_cache_key(address)}.gpkg"
    if gpkg_path.exists():
        gpkg_path.unlink()

    map_previews = _build_map_previews(geojson, address, cache_dir)
    vector_layer = _ensure_vector_layer(geojson, address, cache_dir)

    summary = _summary_stats(geojson, geocode)
    summary["zone_type"] = "analysis_grid"

    result = {
        "address": address,
        "matched_address": geocode.get("matched_address") or address,
        "geocode": geocode,
        "summary": summary,
        "map_layers": map_previews,
        "vector_layer": vector_layer,
        "sources": {
            "geocoder": "OpenStreetMap Nominatim",
            "tracts": zone_source,
            "demographics": "Not available for this region (US Census ACS only).",
            "vector_layer": "Cached GeoPackage + GeoJSON (MapLibre)",
        },
    }
    return to_json_safe(result)
