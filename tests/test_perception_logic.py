import math
import random
import unittest
from datetime import datetime

import support  # noqa: F401
from app.perception import greeting, identity
from app.perception.presence import Presence


def vector(seed, base=None, noise=0.0):
    rng = random.Random(seed)
    values = [rng.gauss(0, 1) for _ in range(128)]
    if base is not None:
        values = [b + noise * v for b, v in zip(base, values)]
    return values


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.owner = vector(1)
        self.enrolled = [vector(seed, self.owner, 0.35) for seed in range(2, 8)]

    def test_owner_matches(self):
        match, score = identity.match(vector(99, self.owner, 0.35), self.enrolled)
        self.assertTrue(match)
        self.assertGreater(score, identity.THRESHOLD)

    def test_stranger_does_not_match(self):
        match, score = identity.match(vector(500), self.enrolled)
        self.assertFalse(match)
        self.assertLess(score, identity.THRESHOLD)

    def test_nothing_enrolled_or_bad_input(self):
        self.assertEqual(identity.match(self.owner, []), (False, 0.0))
        self.assertEqual(identity.match([1.0] * 5, self.enrolled), (False, 0.0))
        self.assertEqual(identity.match([0.0] * 128, self.enrolled), (False, 0.0))
        self.assertEqual(identity.match(None, self.enrolled), (False, 0.0))

    def test_enrolment_keeps_varied_samples(self):
        samples = [vector(seed, self.owner, 0.05) for seed in range(40)] + [vector(seed, self.owner, 0.6) for seed in range(40, 50)]
        kept = identity.condense(samples, keep=12)
        self.assertLessEqual(len(kept), 12)
        self.assertGreaterEqual(len(kept), 3)
        for item in kept:
            self.assertAlmostEqual(math.hypot(*item), 1.0, places=5)
        with self.assertRaises(ValueError):
            identity.condense([vector(1)], keep=12)


class PresenceTests(unittest.TestCase):
    def test_first_sighting_ever_is_a_first_meeting(self):
        presence = Presence()
        event = presence.update(0, face=True, owner=True)
        self.assertEqual(event, {"kind": "arrived", "away_seconds": None})
        self.assertEqual(presence.state, "home")

    def test_short_absence_no_greeting(self):
        presence = Presence(last_owner_seen=0)
        presence.update(0, face=True, owner=True)
        self.assertIsNone(presence.update(5 * 60, face=False, owner=False))
        self.assertIsNone(presence.update(20 * 60, face=True, owner=True))
        self.assertEqual(presence.state, "home")

    def test_long_absence_greets_once(self):
        presence = Presence(last_owner_seen=0)
        presence.update(0, face=True, owner=True)
        left = presence.update(11 * 60, face=False, owner=False)
        self.assertEqual(left, {"kind": "left"})
        self.assertEqual(presence.state, "away")
        self.assertIsNone(presence.update(20 * 60, face=False, owner=False))
        arrived = presence.update(95 * 60, face=True, owner=True)
        self.assertEqual(arrived, {"kind": "arrived", "away_seconds": 95 * 60})
        self.assertIsNone(presence.update(96 * 60, face=True, owner=True))

    def test_stranger_is_not_greeted_and_does_not_reset_the_clock(self):
        presence = Presence(last_owner_seen=0)
        presence.update(0, face=True, owner=True)
        presence.update(15 * 60, face=False, owner=False)
        self.assertIsNone(presence.update(40 * 60, face=True, owner=False))
        self.assertEqual(presence.someone_else, True)
        arrived = presence.update(60 * 60, face=True, owner=True)
        self.assertEqual(arrived["away_seconds"], 60 * 60)

    def test_remembered_last_sighting_survives_a_restart(self):
        presence = Presence(last_owner_seen=1000)
        event = presence.update(1000 + 3 * 3600, face=True, owner=True)
        self.assertEqual(event, {"kind": "arrived", "away_seconds": 3 * 3600})
        self.assertEqual(presence.last_owner_seen, 1000 + 3 * 3600)


class GreetingTests(unittest.TestCase):
    def at(self, hour):
        return datetime(2026, 11, 17, hour, 15)

    def test_time_of_day_and_duration(self):
        text = greeting.compose(self.at(8), 2 * 3600 + 10 * 60, ["Review the pull request", "Call the dentist"], None, None)
        self.assertTrue(text.startswith("Good morning."))
        self.assertIn("2 hours 10 minutes", text)
        self.assertIn("2 open tasks", text)
        self.assertIn("Review the pull request", text)
        self.assertTrue(greeting.compose(self.at(14), 3600, [], None, None).startswith("Good afternoon."))
        self.assertTrue(greeting.compose(self.at(21), 3600, [], None, None).startswith("Good evening."))
        self.assertTrue(greeting.compose(self.at(2), 3600, [], None, None).startswith("Welcome back."))

    def test_durations(self):
        self.assertIn("45 minutes", greeting.compose(self.at(10), 45 * 60, [], None, None))
        self.assertIn("1 hour", greeting.compose(self.at(10), 3600, [], None, None))
        self.assertIn("3 days", greeting.compose(self.at(10), 3 * 86400 + 600, [], None, None))

    def test_air_and_next_mission(self):
        air = {"pm25": 75.9, "india_aqi": 152, "band": "moderate"}
        text = greeting.compose(self.at(18), 3 * 3600, ["One"], "Morning briefing at 9:00 am", air)
        self.assertIn("1 open task", text)
        self.assertIn("air is moderate", text.lower())
        self.assertIn("152", text)
        self.assertIn("Morning briefing", text)

    def test_first_meeting(self):
        text = greeting.compose(self.at(10), None, [], None, None)
        self.assertIn("I'll greet you", text)
        self.assertNotIn("away", text)


if __name__ == "__main__":
    unittest.main()
