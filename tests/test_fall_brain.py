import unittest

import numpy as np

import support  # noqa: F401  (puts the worker on the path)

from app.health import investigate
from app.health.checks import fall
from app.perception import light


def standing(y=0.4):
    return {"visible": True, "points": {"l_shoulder": [0.4, y, 0.9], "r_shoulder": [0.6, y, 0.9]}}


GONE = {"visible": False, "points": {}}


class CoveredLensTests(unittest.TestCase):
    """Covering the lens looks like a fall: the hand drops across the body, then the body vanishes."""

    def reach_and_cover(self, check, t=0.0):
        check.pose(standing(0.35), t)
        check.pose(standing(0.65), t + 0.5)      # the hand drags the shoulders' estimate down
        return t + 0.5

    def test_covering_the_lens_is_not_a_fall(self):
        check = fall.Check()
        t = self.reach_and_cover(check)
        check.sight(True, t + 1.0)
        signals = []
        for second in range(2, 40):
            signals += check.pose(GONE, t + second)
        self.assertEqual(signals, [])

    def test_without_knowing_about_the_cover_it_would_have_fired(self):
        check = fall.Check()
        t = self.reach_and_cover(check)
        signals = []
        for second in range(1, 15):
            signals += check.pose(GONE, t + second)
        self.assertEqual([s.kind for s in signals], ["fall"])   # the old behaviour this fixes

    def test_after_uncovering_the_picture_settles_first(self):
        check = fall.Check()
        check.sight(True, 0.0)
        check.sight(False, 20.0)
        self.assertEqual(check.pose(standing(0.3), 21.0), [])
        self.assertEqual(len(check.history), 0)   # nothing counted while it settles
        check.pose(standing(0.3), 26.0)
        self.assertEqual(len(check.history), 1)

    def test_a_real_fall_is_still_caught(self):
        check = fall.Check()
        check.sight(True, 0.0)
        check.sight(False, 5.0)
        check.pose(standing(0.35), 20.0)
        check.pose(standing(0.7), 20.6)
        signals = []
        for second in range(1, 14):
            signals += check.pose(standing(0.7), 20.6 + second)
        self.assertEqual([s.kind for s in signals], ["fall"])


class LensDetectionTests(unittest.TestCase):
    def test_a_covered_lens_is_blind(self):
        rng = np.random.default_rng(0)
        for level in (2, 8, 20, 35):
            frame = np.clip(rng.normal(level, 3, (480, 640, 3)), 0, 255).astype(np.uint8)
            self.assertTrue(light.blind(frame), level)

    def test_a_dark_room_with_shapes_is_not_blind(self):
        frame = np.full((480, 640, 3), 6, np.uint8)
        frame[100:380, 220:420] = 30      # a dim figure against a dark wall
        frame[40:60, 500:600] = 70        # a lit screen edge
        self.assertFalse(light.blind(frame))

    def test_a_normal_picture_is_not_blind(self):
        self.assertFalse(light.blind(np.full((480, 640, 3), 120, np.uint8)))


class Senses:
    def __init__(self, idle=None, covered=(), unavailable=(), answers=None, desk_view=True):
        self.desk_view = desk_view
        self.idle, self.covered_set, self.unavailable = idle, set(covered), set(unavailable)
        self.answers = dict(answers or {})
        self.asked = []

    def build(self):
        return investigate.Senses(
            idle_s=lambda: self.idle,
            covered=lambda camera: camera in self.covered_set,
            available=lambda camera: camera not in self.unavailable,
            frames=lambda camera: self.asked.append(camera) or [b"jpeg-" + camera.encode()],
            aim=lambda camera: self.desk_view and camera == "room",
            see=lambda question, frames: self.answers.get(frames[0].decode()[5:], "UNSURE"),
        )


class InvestigationTests(unittest.TestCase):
    def test_typing_means_fine_without_looking(self):
        senses = Senses(idle=3)
        found = investigate.investigate(senses.build())
        self.assertFalse(found.verdict)
        self.assertEqual(senses.asked, [])
        self.assertIn("keyboard or mouse", found.trail[0])

    def test_the_room_camera_turns_to_the_desk_when_the_desk_saw_it(self):
        senses = Senses(idle=60, answers={"room": "FINE"})
        found = investigate.investigate(senses.build(), "desk")
        self.assertFalse(found.verdict)
        self.assertEqual(senses.asked, ["room"])
        self.assertIn("turned to the desk", found.trail[-1])

    def test_when_the_room_camera_saw_it_the_desk_webcam_looks_first(self):
        senses = Senses(idle=60, answers={"desk": "FINE"})
        found = investigate.investigate(senses.build(), "room")
        self.assertFalse(found.verdict)
        self.assertEqual(senses.asked, ["desk"])

    def test_a_covered_camera_is_skipped_not_trusted(self):
        senses = Senses(idle=60, covered={"desk"}, answers={"room": "UNSURE"})
        found = investigate.investigate(senses.build(), "desk")
        self.assertIsNone(found.verdict)
        self.assertEqual(senses.asked, ["room"])
        self.assertTrue(any("covered" in step for step in found.trail))

    def test_an_empty_picture_never_clears_a_fall(self):
        senses = Senses(idle=60, answers={"room": "UNSURE", "desk": "UNSURE"})
        self.assertIsNone(investigate.investigate(senses.build()).verdict)

    def test_someone_on_the_floor_is_reported(self):
        senses = Senses(idle=60, answers={"room": "FALLEN"})
        found = investigate.investigate(senses.build())
        self.assertTrue(found.verdict)
        self.assertIn("on the floor", found.trail[-1])

    def test_no_room_camera_means_the_desk_looks_again(self):
        senses = Senses(idle=None, unavailable={"room"}, answers={"desk": "FINE"})
        found = investigate.investigate(senses.build())
        self.assertFalse(found.verdict)
        self.assertIn("not set up", found.trail[0])

    def test_without_a_saved_desk_view_it_says_so_and_never_claims_it_turned(self):
        senses = Senses(idle=60, answers={"room": "FINE"}, desk_view=False)
        found = investigate.investigate(senses.build(), "desk")
        self.assertIn("no saved desk view", found.trail[1])
        self.assertNotIn("turned", found.trail[-1])

    def test_a_failing_sense_is_not_a_crash(self):
        def broken(*args):
            raise RuntimeError("camera gone")

        senses = investigate.Senses(idle_s=broken, covered=broken, available=lambda c: True, frames=broken, see=broken)
        self.assertIsNone(investigate.investigate(senses).verdict)

    def test_answers_are_read_strictly(self):
        self.assertEqual(investigate.verdict_of("**FINE**."), "fine")
        self.assertEqual(investigate.verdict_of("fallen, the person is on the floor"), "fallen")
        self.assertEqual(investigate.verdict_of("I think they are fine"), "unsure")
        self.assertEqual(investigate.verdict_of(None), "unsure")


if __name__ == "__main__":
    unittest.main()
