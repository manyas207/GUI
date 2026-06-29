"""Parse user-supplied LST ground-truth readings."""

from __future__ import annotations

import csv
import io
import re
from typing import Any


def _parse_float_list(text: str) -> list[float]:
    values: list[float] = []
    for part in re.split(r"[,;\s]+", text.strip()):
        part = part.strip()
        if not part:
            continue
        try:
            values.append(float(part))
        except ValueError:
            continue
    return values


def parse_ground_truth_text(text: str | None) -> dict[str, Any]:
    """Parse comma/newline-separated reference temperatures (°C)."""
    if not text or not str(text).strip():
        return {}
    temps = _parse_float_list(str(text))
    if not temps:
        return {}
    return {"ref_temps_C": temps, "source": "user"}


def parse_ground_truth_csv(content: str | bytes) -> dict[str, Any]:
    """Parse CSV with columns temperature_C (required) and optional label, latitude, longitude."""
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        return {}

    fields = {f.lower().strip(): f for f in reader.fieldnames if f}
    temp_key = next(
        (fields[k] for k in ("temperature_c", "temp_c", "temp", "temperature", "lst_c", "value") if k in fields),
        None,
    )
    if not temp_key:
        return {}

    label_key = fields.get("label") or fields.get("name") or fields.get("site")
    lat_key = fields.get("latitude") or fields.get("lat")
    lon_key = fields.get("longitude") or fields.get("lon")

    points: list[dict[str, Any]] = []
    ref_temps: list[float] = []
    for row in reader:
        try:
            temp = float(row[temp_key])
        except (TypeError, ValueError, KeyError):
            continue
        ref_temps.append(temp)
        point: dict[str, Any] = {"temperature_C": temp}
        if label_key and row.get(label_key):
            point["label"] = str(row[label_key]).strip()
        if lat_key and lon_key:
            try:
                point["latitude"] = float(row[lat_key])
                point["longitude"] = float(row[lon_key])
            except (TypeError, ValueError):
                pass
        points.append(point)

    if not ref_temps:
        return {}
    out: dict[str, Any] = {"ref_temps_C": ref_temps, "points": points, "source": "user_csv"}
    return out


def merge_ground_truth(*parts: dict[str, Any] | None) -> dict[str, Any]:
    """Merge text and CSV ground-truth payloads (CSV points take precedence)."""
    merged: dict[str, Any] = {}
    for part in parts:
        if not part:
            continue
        if part.get("ref_temps_C"):
            merged.setdefault("ref_temps_C", [])
            merged["ref_temps_C"].extend(part["ref_temps_C"])
        if part.get("points"):
            merged["points"] = part["points"]
        if part.get("source"):
            merged["source"] = part["source"]
    if merged.get("points"):
        merged["ref_temps_C"] = [p["temperature_C"] for p in merged["points"]]
    elif merged.get("ref_temps_C"):
        merged["ref_temps_C"] = list(merged["ref_temps_C"])
    return merged


def normalize_ground_truth(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {}
    out = dict(raw)
    temps = out.get("ref_temps_C") or []
    out["ref_temps_C"] = [float(t) for t in temps if t is not None]
    points = out.get("points") or []
    normalized_points: list[dict[str, Any]] = []
    for pt in points:
        try:
            temp = float(pt["temperature_C"])
        except (KeyError, TypeError, ValueError):
            continue
        entry: dict[str, Any] = {"temperature_C": temp}
        if pt.get("label"):
            entry["label"] = str(pt["label"])
        if pt.get("latitude") is not None and pt.get("longitude") is not None:
            entry["latitude"] = float(pt["latitude"])
            entry["longitude"] = float(pt["longitude"])
        normalized_points.append(entry)
    if normalized_points:
        out["points"] = normalized_points
        out["ref_temps_C"] = [p["temperature_C"] for p in normalized_points]
    return out
