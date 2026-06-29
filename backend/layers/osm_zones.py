"""OpenStreetMap administrative boundaries as analysis zones (global cities)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "Geospatial-GUI-1/1.0"


def _ring_area_km2(ring: list[list[float]]) -> float:
  if len(ring) < 3:
    return 0.0
  from math import cos, radians

  area = 0.0
  lat_ref = radians(sum(p[1] for p in ring) / len(ring))
  for i in range(len(ring)):
    lon1, lat1 = ring[i]
    lon2, lat2 = ring[(i + 1) % len(ring)]
    x1 = lon1 * 111.32 * cos(lat_ref)
    y1 = lat1 * 110.574
    x2 = lon2 * 111.32 * cos(lat_ref)
    y2 = lat2 * 110.574
    area += x1 * y2 - x2 * y1
  return abs(area) / 2.0


def _relation_to_features(relation: dict, nodes: dict[int, tuple[float, float]]) -> list[dict]:
  members = relation.get("members") or []
  outers = [m for m in members if m.get("type") == "way" and m.get("role") == "outer"]
  if not outers:
    return []

  tags = relation.get("tags") or {}
  name = tags.get("name") or tags.get("official_name") or f"Zone {relation.get('id')}"
  geoid = f"OSM{relation.get('id')}"

  features: list[dict] = []
  for member in outers:
    geom = member.get("geometry")
    if not geom:
      continue
    ring = [[pt["lon"], pt["lat"]] for pt in geom if "lat" in pt and "lon" in pt]
    if len(ring) < 4:
      continue
    if ring[0] != ring[-1]:
      ring.append(ring[0])
    area_km2 = _ring_area_km2(ring)
    if area_km2 < 0.05:
      continue
    features.append(
      {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {
          "GEOID": geoid,
          "acs_name": name,
          "population": None,
          "median_income_usd": None,
          "hispanic_pct": None,
          "black_pct": None,
          "population_density_per_km2": None,
          "zone_area_km2": round(area_km2, 3),
        },
      }
    )
  return features


def fetch_osm_admin_zones(
  latitude: float,
  longitude: float,
  *,
  radius_m: int = 12000,
  timeout: int = 45,
) -> dict | None:
  """Return GeoJSON FeatureCollection of OSM admin zones near a point."""
  query = f"""
  [out:json][timeout:25];
  (
    relation["boundary"="administrative"]["admin_level"~"8|9|10"](around:{radius_m},{latitude},{longitude});
  );
  out geom;
  """
  data = urllib.parse.urlencode({"data": query}).encode("utf-8")
  request = urllib.request.Request(
    OVERPASS_URL,
    data=data,
    headers={"User-Agent": USER_AGENT},
    method="POST",
  )
  try:
    with urllib.request.urlopen(request, timeout=timeout) as response:
      payload = json.loads(response.read().decode("utf-8"))
  except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
    return None

  elements = payload.get("elements") or []
  relations = [el for el in elements if el.get("type") == "relation"]
  if not relations:
    return None

  features: list[dict] = []
  seen: set[str] = set()
  for relation in sorted(relations, key=lambda r: int(r.get("tags", {}).get("admin_level", "99"))):
    for feat in _relation_to_features(relation, {}):
      geoid = feat["properties"]["GEOID"]
      if geoid in seen:
        continue
      seen.add(geoid)
      features.append(feat)

  if len(features) < 3:
    return None
  if len(features) > 120:
    features = features[:120]

  return {"type": "FeatureCollection", "features": features}
