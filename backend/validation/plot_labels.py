"""Short labels and copy for validation charts."""

from __future__ import annotations

import re


def short_scene_label(label: str) -> str:
    """Turn a Landsat/HLS product id into a readable scene date."""
    text = (label or "").strip()
    if not text:
        return "Satellite scene"
    dates = re.findall(r"(20\d{6})", text)
    if dates:
        d = dates[0]
        return f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
    if len(text) > 28:
        return text[:25] + "…"
    return text
