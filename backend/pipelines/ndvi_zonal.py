"""Join NDVI GeoTIFF values to census tract polygons."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.mask import mask

from backend.core.constants import TRACT_LAYER

NDVI_NODATA = -9999.0
MIN_TRACT_PIXELS = 5


def _density_label(mean_ndvi: float | None) -> str | None:
    if mean_ndvi is None:
        return None
    if mean_ndvi < 0.0:
        return "Water / Negative NDVI"
    if mean_ndvi < 0.2:
        return "Bare / Non-vegetation"
    if mean_ndvi < 0.4:
        return "Sparse vegetation"
    if mean_ndvi < 0.6:
        return "Moderate vegetation"
    return "Dense vegetation"


def _valid_ndvi_values(band: np.ndarray, nodata: float | None) -> np.ndarray:
    valid = np.isfinite(band)
    if nodata is not None:
        valid &= band != nodata
    valid &= band != NDVI_NODATA
    valid &= band >= -1.0
    valid &= band <= 1.0
    return band[valid]


def enrich_tracts_with_ndvi(
    tract_gdf: gpd.GeoDataFrame,
    ndvi_tif: Path,
    *,
    out_gpkg: Path,
    out_geojson: Path | None = None,
    min_pixels: int = MIN_TRACT_PIXELS,
) -> gpd.GeoDataFrame:
    """Add tract-level NDVI statistics and write GPKG (+ optional GeoJSON)."""
    ndvi_tif = Path(ndvi_tif)
    if not ndvi_tif.exists():
        raise FileNotFoundError(f"NDVI raster not found: {ndvi_tif}")

    gdf = tract_gdf.copy()
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")

    means: list[float | None] = []
    mins: list[float | None] = []
    maxes: list[float | None] = []
    veg_pct: list[float | None] = []
    labels: list[str | None] = []
    pixel_counts: list[int | None] = []

    with rasterio.open(ndvi_tif) as src:
        nodata = src.nodata if src.nodata is not None else NDVI_NODATA
        gdf_proj = gdf.to_crs(src.crs)
        for geom in gdf_proj.geometry:
            if geom is None or geom.is_empty:
                means.append(None)
                mins.append(None)
                maxes.append(None)
                veg_pct.append(None)
                labels.append(None)
                pixel_counts.append(None)
                continue
            try:
                data, _ = mask(src, [geom], crop=True, nodata=np.nan)
                values = _valid_ndvi_values(data[0].astype("float64"), nodata)
                if values.size < min_pixels:
                    means.append(None)
                    mins.append(None)
                    maxes.append(None)
                    veg_pct.append(None)
                    labels.append(None)
                    pixel_counts.append(int(values.size))
                    continue

                mean = round(float(values.mean()), 4)
                means.append(mean)
                mins.append(round(float(values.min()), 4))
                maxes.append(round(float(values.max()), 4))
                veg_pct.append(round(float(np.count_nonzero(values >= 0.2) * 100.0 / values.size), 2))
                labels.append(_density_label(mean))
                pixel_counts.append(int(values.size))
            except (ValueError, rasterio.errors.RasterioError):
                means.append(None)
                mins.append(None)
                maxes.append(None)
                veg_pct.append(None)
                labels.append(None)
                pixel_counts.append(None)

    gdf["ndvi_mean"] = means
    gdf["ndvi_min"] = mins
    gdf["ndvi_max"] = maxes
    gdf["ndvi_veg_pct"] = veg_pct
    gdf["ndvi_density"] = labels
    gdf["ndvi_pixel_count"] = pixel_counts

    out_gpkg.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(out_gpkg, driver="GPKG", layer=TRACT_LAYER)

    if out_geojson is not None:
        out_geojson.write_text(gdf.to_json(), encoding="utf-8")

    return gdf
