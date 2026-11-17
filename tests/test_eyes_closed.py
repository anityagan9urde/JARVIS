import unittest
from types import SimpleNamespace

import support  # noqa: F401  (puts the worker on the path)

from app.perception.child import MoodStage


def seen(eye_open):
    return SimpleNamespace(face=True, eye_open=eye_open, head_pitch=-4.0)


LOST = SimpleNamespace(face=False, eye_open=0.0, head_pitch=0.0)


class EyesClosedTests(unittest.TestCase):
    def setUp(self):
        self.stage = MoodStage({})

    def closed_s(self, t):
        return self.stage.body(t)["eyes_closed_s"]

    def test_counts_while_closed_and_resets_on_opening(self):
        for t in range(0, 11):
            self.stage._track_eyes(seen(0.1), float(t))
        self.assertEqual(self.closed_s(10.0), 10.0)
        self.stage._track_eyes(seen(0.8), 11.0)
        self.assertEqual(self.closed_s(11.0), 0.0)

    def test_head_on_the_desk_keeps_counting(self):
        for t in range(0, 8):
            self.stage._track_eyes(seen(0.1), float(t))
        for t in range(8, 40):
            self.stage._track_eyes(LOST, float(t))
        self.assertEqual(self.closed_s(39.0), 39.0)

    def test_walking_away_with_open_eyes_does_not_count(self):
        self.stage._track_eyes(seen(0.9), 0.0)
        self.stage._track_eyes(seen(0.1), 1.0)  # a blink as you stand up
        for t in range(2, 40):
            self.stage._track_eyes(LOST, float(t))
        self.assertEqual(self.closed_s(39.0), 0.0)

    def test_gives_up_after_two_minutes_out_of_view(self):
        for t in range(0, 8):
            self.stage._track_eyes(seen(0.1), float(t))
        for t in range(8, 140):
            self.stage._track_eyes(LOST, float(t))
        self.assertEqual(self.closed_s(139.0), 0.0)

    def test_body_summary_has_every_field_the_checks_read(self):
        self.stage._track_eyes(seen(0.9), 0.0)
        body = self.stage.body(1.0)
        for key in ("face", "eyes_closed_s", "still_s", "perclos", "yawns", "long_closures", "blink_rate", "gaze_on",
                    "away_hold_s", "brow", "press", "pitch"):
            self.assertIn(key, body)
