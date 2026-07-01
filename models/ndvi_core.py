"""Compute NDVI GeoTIFF from Landsat Red (B4) and NIR (B5) surface reflectance bands."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio

from backend.pipelines.sr_scaling import (
    PRODUCT_HLS,
    PRODUCT_LANDSAT_C2,
    PRODUCT_REFLECTANCE,
    detect_sr_product,
    dn_to_reflectance,
    read_sr_band,
)

NDVI_NODATA = -9999.0
MAX_REFLECTANCE = 1.6


def compute_ndvi(red_path: str, nir_path: str, out_dir: str) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    product = detect_sr_product(red_path, nir_path)
    red_dn = read_sr_band(red_path, product=product)
    nir_dn = read_sr_band(nir_path, product=product)

    if red_dn.shape != nir_dn.shape:
        raise ValueError("Red Band B4 and NIR Band B5 must have the same dimensions.")

    red, nir = dn_to_reflectance(red_dn, nir_dn, product)

    valid = ~(red_dn.mask | nir_dn.mask)
    valid &= np.isfinite(red) & np.isfinite(nir)
    valid &= (red >= 0) & (nir >= 0)
    valid &= (red <= MAX_REFLECTANCE) & (nir <= MAX_REFLECTANCE)

    denominator = red + nir
    ndvi = np.full(red.shape, NDVI_NODATA, dtype="float32")
    use = valid & (denominator > 1e-6)
    ndvi[use] = ((nir[use] - red[use]) / denominator[use]).astype("float32")
    ndvi = np.clip(ndvi, -1, 1)
    ndvi[~use] = NDVI_NODATA

    with rasterio.open(red_path) as red_src:
        profile = red_src.profile.copy()

    ndvi_tif = out_dir / "ndvi.tif"
    ndvi_profile = profile.copy()
    ndvi_profile.update(
        count=1,
        dtype="float32",
        nodata=NDVI_NODATA,
        compress="lzw",
    )
    with rasterio.open(ndvi_tif, "w", **ndvi_profile) as dst:
        dst.write(ndvi, 1)
        dst.set_band_description(1, "NDVI")

    valid_ndvi = ndvi[(ndvi != NDVI_NODATA) & np.isfinite(ndvi)]
    valid_pixels = int(valid_ndvi.size)
    total_pixels = int(ndvi.size)
    product_label = {
        PRODUCT_HLS: "HLS L30",
        PRODUCT_LANDSAT_C2: "Landsat Collection 2 L2",
        PRODUCT_REFLECTANCE: "pre-scaled reflectance",
    }[product]

    stats = {
        "ndvi_scene_mean": round(float(valid_ndvi.mean()), 3) if valid_pixels else None,
        "ndvi_scene_min": round(float(valid_ndvi.min()), 3) if valid_pixels else None,
        "ndvi_scene_max": round(float(valid_ndvi.max()), 3) if valid_pixels else None,
        "ndvi_valid_pixel_pct": round(100.0 * valid_pixels / total_pixels, 1) if total_pixels else 0.0,
        "sr_product": product,
        "geotiff": str(ndvi_tif),
    }

    logs = (
        f"NDVI ({product_label})\n"
        f"  valid pixels: {valid_pixels:,} / {total_pixels:,} "
        f"({stats['ndvi_valid_pixel_pct']}%)\n"
    )
    if valid_pixels:
        logs += (
            f"  scene NDVI  min={stats['ndvi_scene_min']}  "
            f"mean={stats['ndvi_scene_mean']}  max={stats['ndvi_scene_max']}\n"
        )
    logs += f"  output: {ndvi_tif}"

    return {"stats": stats, "logs": logs}
