from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio


def compute_vegetation_density(red_path: str, nir_path: str, out_dir: str) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    red_path = Path(red_path)
    nir_path = Path(nir_path)

    with rasterio.open(red_path) as red_src, rasterio.open(nir_path) as nir_src:
        red = red_src.read(1).astype("float32")
        nir = nir_src.read(1).astype("float32")

        if red.shape != nir.shape:
            raise ValueError("Red Band B4 and NIR Band B5 must have the same raster dimensions.")

        profile = red_src.profile.copy()
        nodata = red_src.nodata

        valid = np.isfinite(red) & np.isfinite(nir)
        if nodata is not None:
            valid &= red != nodata
            valid &= nir != nodata

        denominator = nir + red
        ndvi = np.full(red.shape, -9999.0, dtype="float32")
        ndvi[valid & (denominator != 0)] = (
            (nir[valid & (denominator != 0)] - red[valid & (denominator != 0)])
            / denominator[valid & (denominator != 0)]
        )

        ndvi = np.clip(ndvi, -1, 1)

        vegetation = np.zeros(red.shape, dtype="uint8")

        vegetation[(ndvi < 0.20) & valid] = 1
        vegetation[(ndvi >= 0.20) & (ndvi < 0.35) & valid] = 2
        vegetation[(ndvi >= 0.35) & (ndvi < 0.50) & valid] = 3
        vegetation[(ndvi >= 0.50) & valid] = 4

        ndvi_tif = out_dir / "vegetation_ndvi.tif"
        vegetation_tif = out_dir / "vegetation_density.tif"

        ndvi_profile = profile.copy()
        ndvi_profile.update(
            count=1,
            dtype="float32",
            nodata=-9999.0,
            compress="lzw",
        )

        with rasterio.open(ndvi_tif, "w", **ndvi_profile) as dst:
            dst.write(ndvi, 1)

        veg_profile = profile.copy()
        veg_profile.update(
            count=1,
            dtype="uint8",
            nodata=0,
            compress="lzw",
        )

        with rasterio.open(vegetation_tif, "w", **veg_profile) as dst:
            dst.write(vegetation, 1)

    valid_ndvi = ndvi[(ndvi != -9999.0) & np.isfinite(ndvi)]
    valid_veg = vegetation[vegetation > 0]

    total_pixels = int(valid_veg.size)

    class_counts = {
        "non_vegetation_pixels": int(np.sum(valid_veg == 1)),
        "sparse_vegetation_pixels": int(np.sum(valid_veg == 2)),
        "moderate_vegetation_pixels": int(np.sum(valid_veg == 3)),
        "dense_vegetation_pixels": int(np.sum(valid_veg == 4)),
    }

    def pct(count: int) -> float:
        return round((count / total_pixels) * 100, 2) if total_pixels else 0.0

    stats = {
        "mean_ndvi": round(float(np.mean(valid_ndvi)), 3) if valid_ndvi.size else None,
        "min_ndvi": round(float(np.min(valid_ndvi)), 3) if valid_ndvi.size else None,
        "max_ndvi": round(float(np.max(valid_ndvi)), 3) if valid_ndvi.size else None,
        "vegetation_valid_pixels": total_pixels,
        **class_counts,
        "non_vegetation_percent": pct(class_counts["non_vegetation_pixels"]),
        "sparse_vegetation_percent": pct(class_counts["sparse_vegetation_pixels"]),
        "moderate_vegetation_percent": pct(class_counts["moderate_vegetation_pixels"]),
        "dense_vegetation_percent": pct(class_counts["dense_vegetation_pixels"]),
        "geotiff": str(vegetation_tif),
        "ndvi_geotiff": str(ndvi_tif),
    }

    logs = (
        f"Vegetation Density Analysis completed. "
        f"NDVI output: {ndvi_tif}; vegetation density output: {vegetation_tif}"
    )

    return {
        "stats": stats,
        "logs": logs,
    }