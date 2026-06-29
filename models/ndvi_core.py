from __future__ import annotations

from pathlib import Path
import numpy as np
import rasterio


def compute_ndbi(nir_path: str, swir_path: str, out_dir: str) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(nir_path) as nir_src, rasterio.open(swir_path) as swir_src:
        nir = nir_src.read(1).astype("float32")
        swir = swir_src.read(1).astype("float32")

        if nir.shape != swir.shape:
            raise ValueError("NIR Band B5 and SWIR Band B6 must have the same dimensions.")

        profile = nir_src.profile.copy()
        nodata = nir_src.nodata

        valid = np.isfinite(nir) & np.isfinite(swir)
        if nodata is not None:
            valid &= nir != nodata
            valid &= swir != nodata

        denominator = swir + nir

        ndbi = np.full(nir.shape, -9999.0, dtype="float32")
        mask = valid & (denominator != 0)

        ndbi[mask] = (swir[mask] - nir[mask]) / denominator[mask]
        ndbi = np.clip(ndbi, -1, 1)

        ndbi_class = np.zeros(nir.shape, dtype="uint8")

        ndbi_class[(ndbi < -0.10) & valid] = 1
        ndbi_class[(ndbi >= -0.10) & (ndbi < 0.00) & valid] = 2
        ndbi_class[(ndbi >= 0.00) & (ndbi < 0.15) & valid] = 3
        ndbi_class[(ndbi >= 0.15) & valid] = 4

        ndbi_tif = out_dir / "ndbi.tif"
        ndbi_class_tif = out_dir / "ndbi_classified.tif"

        ndbi_profile = profile.copy()
        ndbi_profile.update(
            count=1,
            dtype="float32",
            nodata=-9999.0,
            compress="lzw",
        )

        with rasterio.open(ndbi_tif, "w", **ndbi_profile) as dst:
            dst.write(ndbi, 1)

        class_profile = profile.copy()
        class_profile.update(
            count=1,
            dtype="uint8",
            nodata=0,
            compress="lzw",
        )

        with rasterio.open(ndbi_class_tif, "w", **class_profile) as dst:
            dst.write(ndbi_class, 1)

    valid_ndbi = ndbi[(ndbi != -9999.0) & np.isfinite(ndbi)]
    valid_class = ndbi_class[ndbi_class > 0]
    total_pixels = int(valid_class.size)

    def pct(count: int) -> float:
        return round((count / total_pixels) * 100, 2) if total_pixels else 0.0

    non_built = int(np.sum(valid_class == 1))
    low_built = int(np.sum(valid_class == 2))
    moderate_built = int(np.sum(valid_class == 3))
    high_built = int(np.sum(valid_class == 4))

    stats = {
        "mean_ndbi": round(float(np.mean(valid_ndbi)), 3) if valid_ndbi.size else None,
        "min_ndbi": round(float(np.min(valid_ndbi)), 3) if valid_ndbi.size else None,
        "max_ndbi": round(float(np.max(valid_ndbi)), 3) if valid_ndbi.size else None,
        "non_builtup_percent": pct(non_built),
        "low_builtup_percent": pct(low_built),
        "moderate_builtup_percent": pct(moderate_built),
        "high_builtup_percent": pct(high_built),
        "geotiff": str(ndbi_class_tif),
        "ndbi_geotiff": str(ndbi_tif),
    }

    return {
        "stats": stats,
        "logs": f"NDBI completed. Output: {ndbi_tif}",
    }