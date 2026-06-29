"""
ndbi_core.py
------------
Core algorithm for the Normalized Difference Built-Up Index (NDBI) model.

NDBI = (SWIR1 - NIR) / (SWIR1 + NIR)
  > +0.20  → High Built-Up       (dense impervious: downtown, industrial)
  > +0.05  → Moderate Built-Up   (suburban, mixed rooftops/roads)
  >= 0.00  → Low Built-Up / Mixed (peri-urban, sparse structures)
  < 0.00   → Non Built-Up        (vegetation, water, bare soil)

Inputs:  Two single-band Landsat GeoTIFFs — NIR (SR_B5) and SWIR1 (SR_B6).
Outputs: NDBI raster (float32), classified zone raster (uint8),
         zone polygons as GeoPackage (EPSG:4326), statistics dict.

No GUI / FastAPI knowledge in this file — pure algorithm only.
"""

import os
import numpy as np
import rasterio
from rasterio.features import shapes
import geopandas as gpd
from shapely.geometry import shape


# ── Zone definitions ────────────────────────────────────────────────────────
ZONE_CONFIG = {
    1: {"label": "High Built-Up",       "color": "#c0392b", "min_ndbi":  0.20, "max_ndbi":  1.0},
    2: {"label": "Moderate Built-Up",   "color": "#e67e22", "min_ndbi":  0.05, "max_ndbi":  0.20},
    3: {"label": "Low Built-Up / Mixed","color": "#f1c40f", "min_ndbi":  0.00, "max_ndbi":  0.05},
    4: {"label": "Non Built-Up",        "color": "#27ae60", "min_ndbi": -1.0,  "max_ndbi":  0.00},
}


def _mask_nodata(array: np.ndarray, nodata) -> np.ndarray:
    """Return a boolean mask: True = valid pixel."""
    if nodata is not None:
        return array != nodata
    # Fallback: treat exact zero as nodata
    return array != 0


def _classify(ndbi: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Map continuous NDBI values to integer zone IDs (1–4). 0 = nodata."""
    out = np.zeros(ndbi.shape, dtype=np.uint8)
    for zone_id, cfg in ZONE_CONFIG.items():
        if zone_id == 4:                              # last zone: < 0
            mask = valid & (ndbi < cfg["max_ndbi"])
        else:
            mask = valid & (ndbi >= cfg["min_ndbi"]) & (ndbi < cfg["max_ndbi"])
        out[mask] = zone_id
    return out


def run_ndbi(nir_path: str, swir_path: str, output_dir: str) -> dict:
    """
    Compute NDBI and produce output files.

    Parameters
    ----------
    nir_path   : path to Landsat NIR  band GeoTIFF (e.g. SR_B5)
    swir_path  : path to Landsat SWIR1 band GeoTIFF (e.g. SR_B6)
    output_dir : directory where all outputs are written

    Returns
    -------
    dict with keys:
        raster_path      – continuous NDBI GeoTIFF (float32)
        class_raster_path– classified zone GeoTIFF  (uint8, zones 1-4)
        vector_path      – zone polygons GeoPackage  (EPSG:4326)
        stats            – summary statistics dict
    """
    os.makedirs(output_dir, exist_ok=True)

    # ── Read bands ──────────────────────────────────────────────────────────
    with rasterio.open(nir_path) as nir_src:
        nir      = nir_src.read(1).astype(np.float32)
        profile  = nir_src.profile.copy()
        src_crs  = nir_src.crs
        nodata   = nir_src.nodata

    with rasterio.open(swir_path) as swir_src:
        swir = swir_src.read(1).astype(np.float32)

    # ── Validity mask ────────────────────────────────────────────────────────
    valid = _mask_nodata(nir, nodata) & _mask_nodata(swir, nodata)
    # Also mask pixels where both bands are zero (edge fill)
    valid &= ~((nir == 0) & (swir == 0))

    # ── Landsat Collection 2 SR scaling (DN → reflectance) ──────────────────
    # If values look like Collection 2 DNs (uint16, typically > 1000),
    # apply: reflectance = DN * 2.75e-5 - 0.2
    # The offset matters for NDBI accuracy, so we scale when values are large.
    if nir[valid].mean() > 10:          # raw DNs, not already 0-1 reflectance
        nir_r  = np.where(valid, nir  * 2.75e-5 - 0.2, np.nan)
        swir_r = np.where(valid, swir * 2.75e-5 - 0.2, np.nan)
    else:
        nir_r  = np.where(valid, nir,  np.nan)
        swir_r = np.where(valid, swir, np.nan)

    # ── NDBI ─────────────────────────────────────────────────────────────────
    denom = swir_r + nir_r
    denom[denom == 0] = np.nan
    ndbi = np.clip((swir_r - nir_r) / denom, -1.0, 1.0)

    # ── Save continuous NDBI raster ──────────────────────────────────────────
    out_raster = os.path.join(output_dir, "ndbi_output.tif")
    raster_profile = profile.copy()
    raster_profile.update(dtype="float32", count=1, nodata=-9999)
    ndbi_save = np.where(np.isnan(ndbi), -9999, ndbi).astype(np.float32)
    with rasterio.open(out_raster, "w", **raster_profile) as dst:
        dst.write(ndbi_save, 1)

    # ── Classify ─────────────────────────────────────────────────────────────
    classified = _classify(ndbi, ~np.isnan(ndbi))

    out_class = os.path.join(output_dir, "ndbi_classified.tif")
    class_profile = profile.copy()
    class_profile.update(dtype="uint8", count=1, nodata=0)
    with rasterio.open(out_class, "w", **class_profile) as dst:
        dst.write(classified, 1)

    # ── Polygonize ───────────────────────────────────────────────────────────
    features = []
    with rasterio.open(out_class) as src:
        img = src.read(1)
        for geom, val in shapes(img, transform=src.transform):
            zid = int(val)
            if zid in ZONE_CONFIG:
                features.append({
                    "geometry":   shape(geom),
                    "zone_id":    zid,
                    "zone_label": ZONE_CONFIG[zid]["label"],
                })

    if not features:
        raise RuntimeError(
            "NDBI polygonization produced no features. "
            "Check that the NIR and SWIR rasters overlap and are not all nodata."
        )

    gdf = gpd.GeoDataFrame(features, crs=src_crs)
    gdf = gdf.to_crs(epsg=4326)

    # Add area and mean NDBI per polygon
    gdf_proj = gdf.to_crs(epsg=3857)
    gdf["area_km2"] = (gdf_proj.geometry.area / 1e6).round(4)

    # Per-zone summary
    zone_stats = []
    for zid, cfg in ZONE_CONFIG.items():
        pix_mask = classified == zid
        n_pix    = int(pix_mask.sum())
        z_area   = float(gdf.loc[gdf.zone_id == zid, "area_km2"].sum())
        z_ndbi   = float(np.nanmean(ndbi[pix_mask])) if n_pix > 0 else 0.0
        pct      = round(n_pix / int((~np.isnan(ndbi)).sum()) * 100, 2) if (~np.isnan(ndbi)).sum() > 0 else 0.0
        zone_stats.append({
            "zone_id":    zid,
            "zone_label": cfg["label"],
            "pixel_count": n_pix,
            "area_km2":   round(z_area, 4),
            "mean_ndbi":  round(z_ndbi, 4),
            "pct_area":   pct,
        })

    # Add mean_ndbi per polygon for stats display
    ndbi_by_poly = []
    for _, row in gdf.iterrows():
        zid = row["zone_id"]
        matched = [z["mean_ndbi"] for z in zone_stats if z["zone_id"] == zid]
        ndbi_by_poly.append(matched[0] if matched else 0.0)
    gdf["mean_ndbi"] = ndbi_by_poly

    out_gpkg = os.path.join(output_dir, "ndbi_zones.gpkg")
    gdf.to_file(out_gpkg, driver="GPKG")

    valid_ndbi = ndbi[~np.isnan(ndbi)]
    buildup_area = float(
        gdf.loc[gdf.zone_id.isin([1, 2]), "area_km2"].sum()
    )
    total_area = float(gdf["area_km2"].sum())

    stats = {
        "ndbi_min":         round(float(valid_ndbi.min()),  4),
        "ndbi_max":         round(float(valid_ndbi.max()),  4),
        "ndbi_mean":        round(float(valid_ndbi.mean()), 4),
        "ndbi_std":         round(float(valid_ndbi.std()),  4),
        "buildup_area_km2": round(buildup_area, 4),
        "total_area_km2":   round(total_area,   4),
        "buildup_pct":      round(buildup_area / total_area * 100, 2) if total_area > 0 else 0.0,
        "zone_stats":       zone_stats,
    }

    return {
        "raster_path":       out_raster,
        "class_raster_path": out_class,
        "vector_path":       out_gpkg,
        "stats":             stats,
    }
