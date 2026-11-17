import unittest

import support  # noqa: F401
from app.weather import aqi


class AqiTests(unittest.TestCase):
    def test_india_breakpoints(self):
        cases = [(0, 0), (30, 50), (31, 51), (60, 100), (61, 101), (90, 200), (91, 201), (120, 300), (121, 301), (250, 400), (251, 401), (380, 500), (900, 500)]
        for pm25, expected in cases:
            self.assertEqual(aqi.india_aqi(pm25), expected, pm25)
        self.assertEqual(aqi.india_aqi(45), 75)
        self.assertEqual(aqi.india_aqi(85.2), 184)

    def test_us_breakpoints_2024(self):
        cases = [(0, 0), (9.0, 50), (9.1, 51), (35.4, 100), (35.5, 101), (55.4, 150), (55.5, 151), (125.4, 200), (125.5, 201), (225.4, 300), (225.5, 301), (325.4, 500), (999, 500)]
        for pm25, expected in cases:
            self.assertEqual(aqi.us_aqi(pm25), expected, pm25)
        self.assertEqual(aqi.us_aqi(85.2), 172)
        # The older 2012 scale, which Open-Meteo still reports: 85.2 reads 166 there.
        self.assertEqual(aqi.us_aqi(85.2, version=2012), 166)

    def test_us_inverse_round_trip(self):
        for pm25 in (0, 5, 9.0, 12, 35.4, 40, 55.4, 85.2, 125.4, 200, 300):
            back = aqi.pm25_from_us_aqi(aqi.us_aqi(pm25))
            self.assertAlmostEqual(back, pm25, delta=0.8, msg=pm25)
        self.assertAlmostEqual(aqi.pm25_from_us_aqi(165), 75.5, delta=0.5)
        self.assertAlmostEqual(aqi.pm25_from_us_aqi(165, version=2012), 82.5, delta=0.5)
        for pm25 in (5, 12, 40, 85.2, 200):
            self.assertAlmostEqual(aqi.pm25_from_us_aqi(aqi.us_aqi(pm25, version=2012), version=2012), pm25, delta=0.8)
        self.assertEqual(aqi.pm25_from_us_aqi(600), aqi.pm25_from_us_aqi(500))

    def test_india_bands(self):
        names = [(0, 'good'), (50, 'good'), (51, 'satisfactory'), (101, 'moderate'), (201, 'poor'), (301, 'very poor'), (401, 'severe'), (500, 'severe')]
        for value, name in names:
            self.assertEqual(aqi.india_band(value), name, value)

    def test_humidity_correction(self):
        self.assertAlmostEqual(aqi.dry_pm25(40, 30), 40 / (1 + (0.62 / 1.65) / (1 / 0.3 - 1)), places=6)
        self.assertLess(aqi.dry_pm25(40, 90), aqi.dry_pm25(40, 60))
        self.assertLess(aqi.dry_pm25(40, 60), 40)
        self.assertEqual(aqi.dry_pm25(40, 0), 40)
        self.assertEqual(aqi.dry_pm25(40, 100), aqi.dry_pm25(40, 95))
        self.assertEqual(aqi.dry_pm25(40, None), 40)

    def test_invalid_inputs_raise(self):
        for bad in (-1, float('nan'), float('inf'), None, 'x'):
            with self.assertRaises(ValueError, msg=bad):
                aqi.india_aqi(bad)
            with self.assertRaises(ValueError, msg=bad):
                aqi.us_aqi(bad)
        with self.assertRaises(ValueError):
            aqi.pm25_from_us_aqi(-5)
        with self.assertRaises(ValueError):
            aqi.dry_pm25(-3, 50)


if __name__ == '__main__':
    unittest.main()
