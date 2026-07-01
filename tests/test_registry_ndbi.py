import unittest

from models.registry import get_model
from models.ndvi_model import NDVI_MODEL


class RegistryNDBITest(unittest.TestCase):
    def test_ndbi_model_is_registered(self) -> None:
        spec = get_model("ndbi")
        self.assertEqual(spec.id, "ndbi")
        self.assertEqual(spec.label, "NDBI – Urban Built-Up Index")

    def test_ndvi_model_imports(self) -> None:
        self.assertEqual(NDVI_MODEL.id, "ndvi")
        self.assertEqual(NDVI_MODEL.primary_metric, "ndvi_mean")
        self.assertIn("ndvi_mean", NDVI_MODEL.vector_fields)


if __name__ == "__main__":
    unittest.main()
