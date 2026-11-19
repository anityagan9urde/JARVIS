import unittest

import numpy as np

import support  # noqa: F401  (puts the worker on the path)

from app.perception import light
from moodmusic.vision.types import FaceObservation, QualityReport


def scene(level: float, seed: int = 0) -> np.ndarray:
    """A grey room with a warmer, brighter face-sized patch, at a given light level."""
    rng = np.random.default_rng(seed)
    frame = np.full((240, 320, 3), (60, 70, 80), np.float64)
    frame[60:180, 110:210] = (110, 140, 180)
    frame = frame * level + rng.normal(0, 2, frame.shape)
    return np.clip(frame, 0, 255).astype(np.uint8)


FACE = FaceObservation(1, bbox=(110, 60, 100, 120))


def fine(frame, observation):
    return QualityReport(True, None)


class BrightenTests(unittest.TestCase):
    def test_a_well_lit_picture_is_left_alone(self):
        frame = scene(1.4)
        seen, lit = light.brighten(frame)
        self.assertIs(seen, frame)
        self.assertFalse(lit.dim)

    def test_a_dim_picture_is_lifted(self):
        frame = scene(0.25)
        seen, lit = light.brighten(frame)
        self.assertTrue(lit.dim)
        self.assertLess(lit.mean, 30)
        self.assertGreater(light.luma(seen), 2.5 * lit.mean)

    def test_the_face_stays_brighter_than_the_room_and_keeps_its_warmth(self):
        seen, _ = light.brighten(scene(0.25))
        face = seen[70:170, 120:200].reshape(-1, 3).mean(axis=0)
        room = seen[5:50, 5:100].reshape(-1, 3).mean(axis=0)
        self.assertGreater(light.luma(seen[70:170, 120:200]), light.luma(seen[5:50, 5:100]))
        self.assertGreater(face[2], face[0])   # red above blue: skin stays warm
        self.assertGreater(room[2] - room[0], -5)

    def test_a_very_dark_picture_is_smoothed_not_just_amplified(self):
        frame = scene(0.12, seed=3)
        seen, lit = light.brighten(frame)
        self.assertTrue(lit.dim)
        patch = seen[80:160, 130:190].astype(float)
        self.assertLess(patch.std(), 25)


class JudgeTests(unittest.TestCase):
    def test_a_dim_but_readable_face_passes(self):
        frame = scene(0.3)
        seen, lit = light.brighten(frame)
        self.assertTrue(light.judge(fine, frame, seen, FACE, lit).ok)

    def test_the_mood_model_judges_the_brightened_picture(self):
        frame = scene(0.3)
        seen, lit = light.brighten(frame)
        judged = []
        light.judge(lambda picture, observation: judged.append(picture) or QualityReport(True, None), frame, seen, FACE, lit)
        self.assertIs(judged[0], seen)

    def test_a_covered_lens_is_still_called_blocked(self):
        frame = np.full((240, 320, 3), 4, np.uint8)
        seen, lit = light.brighten(frame)
        report = light.judge(fine, frame, seen, FaceObservation(0), lit)
        self.assertFalse(report.ok)
        self.assertIn("blocked", report.issue)

    def test_a_face_with_no_light_on_it_is_refused(self):
        frame = scene(0.3)
        frame[60:180, 110:210] = 3
        seen, lit = light.brighten(frame)
        report = light.judge(fine, frame, seen, FACE, lit)
        self.assertFalse(report.ok)
        self.assertIn("lamp", report.issue)

    def test_other_problems_still_come_through(self):
        frame = scene(0.3)
        seen, lit = light.brighten(frame)
        report = light.judge(lambda p, o: QualityReport(False, "Turn to face the camera"), frame, seen, FACE, lit)
        self.assertEqual(report.issue, "Turn to face the camera")


if __name__ == "__main__":
    unittest.main()
