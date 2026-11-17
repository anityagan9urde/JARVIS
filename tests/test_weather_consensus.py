import unittest
from datetime import datetime, timedelta, timezone

import support  # noqa: F401
from app.weather.consensus import Reading, combine

NOW = datetime(2026, 11, 17, 6, 0, tzinfo=timezone.utc)


def at(minutes_ago=10):
    return (NOW - timedelta(minutes=minutes_ago)).isoformat()


class ConsensusTests(unittest.TestCase):
    def test_single_source(self):
        result = combine([Reading('cams', 'CAMS model', 'model', 85.2, at())], NOW)
        self.assertEqual(result['agreement'], 'single')
        self.assertAlmostEqual(result['pm25'], 85.2)
        self.assertEqual((result['india_aqi'], result['us_aqi'], result['band']), (184, 172, 'moderate'))
        self.assertEqual(result['spread'], [85.2, 85.2])
        self.assertEqual(result['flags'], [])
        self.assertEqual(result['used'], 1)

    def test_agreement(self):
        result = combine([
            Reading('cams', 'CAMS', 'model', 80, at()),
            Reading('waqi:1', 'Mulund West', 'government', 76, at()),
            Reading('sc:1', 'Neighbour', 'citizen', 84, at()),
        ], NOW)
        self.assertEqual(result['agreement'], 'agree')
        self.assertAlmostEqual(result['pm25'], 80)
        self.assertEqual(result['spread'], [76, 84])
        self.assertEqual(result['flags'], [])

    def test_outlier_flagged_and_headline_unmoved(self):
        result = combine([
            Reading('cams', 'CAMS', 'model', 82, at()),
            Reading('waqi:1', 'Mulund West', 'government', 31, at()),
            Reading('sc:1', 'Neighbour', 'citizen', 88, at()),
            Reading('own', 'Balcony', 'own', 86, at()),
        ], NOW)
        self.assertEqual(result['agreement'], 'disagree')
        self.assertGreaterEqual(result['pm25'], 82)
        flags = {(flag['source'], flag['kind']) for flag in result['flags']}
        self.assertEqual(flags, {('government', 'low')})
        self.assertIn('Mulund West', result['flags'][0]['detail'])

    def test_several_stations_count_once(self):
        stations = [Reading(f'waqi:{n}', f'Station {n}', 'government', 30 + n, at()) for n in range(5)]
        result = combine([*stations, Reading('cams', 'CAMS', 'model', 90, at()), Reading('sc:1', 'N', 'citizen', 92, at())], NOW)
        groups = {group['controller']: group for group in result['groups']}
        self.assertEqual(groups['government']['pm25'], 32)
        self.assertEqual(len(groups['government']['sources']), 5)
        self.assertGreaterEqual(result['pm25'], 90)

    def test_own_sensor_outweighs_one_other(self):
        result = combine([Reading('cams', 'CAMS', 'model', 60, at()), Reading('own', 'Balcony', 'own', 100, at())], NOW)
        self.assertAlmostEqual(result['pm25'], 100)

    def test_stale_excluded_but_listed(self):
        result = combine([
            Reading('cams', 'CAMS', 'model', 70, at()),
            Reading('waqi:1', 'Mulund West', 'government', 20, at(minutes_ago=400)),
        ], NOW)
        self.assertEqual(result['used'], 1)
        self.assertEqual([item['source'] for item in result['stale']], ['waqi:1'])
        self.assertEqual(result['agreement'], 'single')

    def test_nothing_usable(self):
        result = combine([], NOW)
        self.assertEqual(result['agreement'], 'none')
        self.assertIsNone(result['pm25'])
        self.assertIsNone(result['india_aqi'])
        result = combine([Reading('x', 'X', 'model', 50, at(minutes_ago=999))], NOW)
        self.assertEqual(result['agreement'], 'none')

    def test_bad_readings_ignored(self):
        result = combine([
            Reading('cams', 'CAMS', 'model', 70, at()),
            Reading('bad', 'Bad', 'citizen', -4, at()),
            Reading('nan', 'Nan', 'citizen', float('nan'), at()),
            Reading('when', 'When', 'citizen', 50, 'not a time'),
        ], NOW)
        self.assertEqual(result['used'], 1)


if __name__ == '__main__':
    unittest.main()
