import unittest

from backend.layers.geocode import geocode_address


class GeocodeUSTest(unittest.TestCase):
    def test_round_rock_geocodes_as_us_county(self) -> None:
        geocode = geocode_address("Round Rock, TX")
        self.assertEqual(geocode["region"], "us")
        self.assertEqual(geocode["state_fips"], "48")
        self.assertIsNotNone(geocode["county_fips"])

    def test_dallas_geocodes_as_us_county(self) -> None:
        geocode = geocode_address("Dallas, TX")
        self.assertEqual(geocode["region"], "us")
        self.assertEqual(geocode["state_fips"], "48")
        self.assertIsNotNone(geocode["county_fips"])


if __name__ == "__main__":
    unittest.main()
