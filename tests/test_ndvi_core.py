import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from backend.pipelines.sr_scaling import PRODUCT_LANDSAT_C2, detect_sr_product, dn_to_reflectance
from models.ndvi_core import compute_ndvi


class NDVICoreTest(unittest.TestCase):
    def test_detect_landsat_product_from_filename(self) -> None:
        product = detect_sr_product(
            "LC08_L2SP_027037_20150602_20200909_02_T1_SR_B4.TIF",
            "LC08_L2SP_027037_20150602_20200909_02_T1_SR_B5.TIF",
        )
        self.assertEqual(product, PRODUCT_LANDSAT_C2)

    def test_dn_to_reflectance_landsat(self) -> None:
        red_dn = np.ma.array([10000.0], mask=[False])
        nir_dn = np.ma.array([20000.0], mask=[False])
        red, nir = dn_to_reflectance(red_dn, nir_dn, PRODUCT_LANDSAT_C2)
        self.assertAlmostEqual(float(red[0]), 0.075, places=3)
        self.assertAlmostEqual(float(nir[0]), 0.35, places=3)

    def test_compute_ndvi_from_landsat_dn(self) -> None:
        width, height = 8, 8
        transform = from_origin(0, height, 1, 1)
        profile = {
            "driver": "GTiff",
            "dtype": "uint16",
            "count": 1,
            "width": width,
            "height": height,
            "transform": transform,
            "crs": "EPSG:32614",
            "nodata": 0,
        }
        red_dn = np.full((height, width), 10000, dtype="uint16")
        nir_dn = np.full((height, width), 14000, dtype="uint16")
        red_dn[2:6, 2:6] = 9000
        nir_dn[2:6, 2:6] = 22000

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            red_path = tmp_path / "LC08_SR_B4.TIF"
            nir_path = tmp_path / "LC08_SR_B5.TIF"
            with rasterio.open(red_path, "w", **profile) as dst:
                dst.write(red_dn, 1)
            with rasterio.open(nir_path, "w", **profile) as dst:
                dst.write(nir_dn, 1)

            result = compute_ndvi(str(red_path), str(nir_path), str(tmp_path / "out"))
            stats = result["stats"]
            self.assertEqual(stats["sr_product"], PRODUCT_LANDSAT_C2)
            self.assertIsNotNone(stats["ndvi_scene_mean"])
            self.assertGreater(stats["ndvi_scene_max"], stats["ndvi_scene_min"])


if __name__ == "__main__":
    unittest.main()
