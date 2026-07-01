"""Surface reflectance scaling for Landsat / HLS single-band uploads."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio

PRODUCT_HLS = "hls"
PRODUCT_LANDSAT_C2 = "landsat_c2"
PRODUCT_REFLECTANCE = "reflectance"

HLS_NODATA = -9999
LANDSAT_NODATA = 0

HLS_SR_SCALE = 0.0001
LANDSAT_SR_SCALE = 0.0000275
LANDSAT_SR_OFFSET = -0.2


def default_nodata(product: str) -> int:
    return HLS_NODATA if product == PRODUCT_HLS else LANDSAT_NODATA


def detect_sr_product(*paths: str) -> str:
    """Infer scaling from filenames or DN value range."""
    names = " ".join(Path(path).name for path in paths).upper()
    if "HLS." in names or "HLS.L30" in names or "HLS.S30" in names:
        return PRODUCT_HLS
    if any(
        token in names
        for token in ("LC08_", "LC09_", "LC07_", "LE07_", "_SR_B4", "_SR_B5", "LANDSAT")
    ):
        return PRODUCT_LANDSAT_C2

    sample = _sample_band_values(paths[0])
    if sample.size == 0:
        return PRODUCT_LANDSAT_C2
    if float(np.nanpercentile(sample, 99)) > 1.5:
        return PRODUCT_LANDSAT_C2
    return PRODUCT_REFLECTANCE


def read_sr_band(path: str, *, product: str) -> np.ma.MaskedArray:
    nodata = default_nodata(product) if product != PRODUCT_REFLECTANCE else None
    with rasterio.open(path) as src:
        band = src.read(1, masked=True).astype("float64")
        if band.mask is np.ma.nomask:
            band = np.ma.MaskedArray(band, mask=np.zeros(band.shape, dtype=bool))
        file_nodata = src.nodata
        if file_nodata is not None:
            band = np.ma.masked_where((band == file_nodata) | band.mask, band)
        elif nodata is not None:
            band = np.ma.masked_where((band == nodata) | band.mask, band)
    return band


def dn_to_reflectance(
    red_dn: np.ma.MaskedArray,
    nir_dn: np.ma.MaskedArray,
    product: str,
) -> tuple[np.ma.MaskedArray, np.ma.MaskedArray]:
    if product == PRODUCT_REFLECTANCE:
        return red_dn, nir_dn
    if product == PRODUCT_HLS:
        return red_dn * HLS_SR_SCALE, nir_dn * HLS_SR_SCALE
    return (
        red_dn * LANDSAT_SR_SCALE + LANDSAT_SR_OFFSET,
        nir_dn * LANDSAT_SR_SCALE + LANDSAT_SR_OFFSET,
    )


def _sample_band_values(path: str, *, max_pixels: int = 50_000) -> np.ndarray:
    with rasterio.open(path) as src:
        band = src.read(1, masked=True).astype("float64").compressed()
    if band.size <= max_pixels:
        return band
    step = max(1, band.size // max_pixels)
    return band[::step]
