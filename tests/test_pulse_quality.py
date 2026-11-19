"""The fixes for real-room pulse readings: harmonic choice, tracking, agreement, true skin, and a locked camera."""
import math
import random
import unittest

import numpy as np

import support  # noqa: F401  (puts the worker on the path)

from app.health import live, rppg
from app.perception import child


def mixed(parts, seconds=20.0, fps=30.0, noise=0.3, seed=2):
    """Skin colour carrying several rhythms: parts is a list of (bpm, strength)."""
    rng = random.Random(seed)
    out = []
    for index in range(int(seconds * fps)):
        t = index / fps
        wave = sum(strength * math.sin(2 * math.pi * bpm / 60 * t + bpm) for bpm, strength in parts)
        out.append((t, 150 + 0.4 * wave + rng.gauss(0, noise), 110 + 1.0 * wave + rng.gauss(0, noise), 90 + 0.3 * wave + rng.gauss(0, noise)))
    return out


class HarmonicTests(unittest.TestCase):
    def test_a_heartbeat_with_its_harmonic_beats_a_lone_slow_rhythm(self):
        # A real pulse is not a pure sine: it carries a second harmonic. A lone slow drift
        # (breathing, light) a little stronger than the fundamental must not win.
        reading = rppg.estimate(mixed([(80, 0.9), (160, 0.6), (45, 1.0)]))
        self.assertLess(abs(reading.bpm - 80), 3, reading)

    def test_tracking_keeps_the_last_good_rate_when_a_rival_is_close(self):
        signal = mixed([(72, 1.0), (165, 1.08)])
        self.assertGreater(rppg.estimate(signal).bpm, 140)  # alone, the slightly stronger rival wins
        self.assertLess(abs(rppg.estimate(signal, previous=72).bpm - 72), 3)

    def test_tracking_lets_go_when_the_old_rate_has_gone(self):
        reading = rppg.estimate(mixed([(95, 1.0)]), previous=70)
        self.assertLess(abs(reading.bpm - 95), 3)


class AgreementTests(unittest.TestCase):
    def test_shows_a_rate_when_recent_estimates_agree(self):
        heart = live.Heart()
        for t, bpm in ((0, 82), (2, 84), (4, 83)):
            heart.add(t, bpm, 0.22)
        self.assertEqual(heart.bpm(4), 83)

    def test_stays_quiet_when_estimates_scatter(self):
        heart = live.Heart()
        for t, bpm in ((0, 83), (2, 43), (4, 157), (6, 91)):
            heart.add(t, bpm, 0.22)
        self.assertIsNone(heart.bpm(6))

    def test_settles_again_once_agreement_returns(self):
        heart = live.Heart()
        for t, bpm in ((0, 83), (2, 43), (4, 157), (6, 78), (8, 79), (10, 80)):
            heart.add(t, bpm, 0.22)
        self.assertEqual(heart.bpm(10), 79)


class SkinTests(unittest.TestCase):
    def test_forehead_and_cheeks_from_the_face_mesh(self):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frame[:, :] = (30, 30, 30)            # background and hair
        frame[150:330, 250:390] = (90, 110, 150)  # skin, in BGR
        landmarks = np.zeros((478, 3), dtype=np.float32)
        landmarks[:, 0] = 320 / 640
        landmarks[:, 1] = 240 / 480
        # Spread the forehead and cheek points over the skin patch.
        for index in child.FOREHEAD:
            landmarks[index] = [(260 + (index * 7) % 120) / 640, (160 + (index * 3) % 40) / 480, 0]
        for index in child.LEFT_CHEEK + child.RIGHT_CHEEK:
            landmarks[index] = [(260 + (index * 5) % 120) / 640, (240 + (index * 3) % 70) / 480, 0]
        red, green, blue = child.skin_colour(frame, (240, 140, 160, 200), landmarks)
        self.assertEqual((round(red), round(green), round(blue)), (150, 110, 90))

    def test_falls_back_to_the_face_box_without_landmarks(self):
        frame = np.full((480, 640, 3), (90, 110, 150), dtype=np.uint8)
        self.assertEqual(tuple(round(c) for c in child.skin_colour(frame, (240, 140, 160, 200))), (150, 110, 90))


class FakeCapture:
    def __init__(self):
        self.calls = []

    def set(self, prop, value):
        self.calls.append((prop, value))
        return True


class LockTests(unittest.TestCase):
    def test_locks_and_restores_the_cameras_automatic_settings(self):
        import cv2

        camera = type("Camera", (), {})()
        camera._cap = FakeCapture()
        self.assertTrue(child.lock_camera(camera, True))
        self.assertIn((cv2.CAP_PROP_AUTO_EXPOSURE, 0.25), camera._cap.calls)
        self.assertIn((cv2.CAP_PROP_AUTO_WB, 0), camera._cap.calls)
        child.lock_camera(camera, False)
        self.assertIn((cv2.CAP_PROP_AUTO_EXPOSURE, 0.75), camera._cap.calls)
        self.assertIn((cv2.CAP_PROP_AUTO_WB, 1), camera._cap.calls)

    def test_a_camera_without_controls_is_left_alone(self):
        self.assertFalse(child.lock_camera(object(), True))


class CloseReadingTests(unittest.TestCase):
    def test_thirty_seconds_of_a_steady_pulse_is_kept(self):
        reading = rppg.consensus(mixed([(70, 1.0)], seconds=30.0))
        self.assertIsNotNone(reading)
        self.assertLess(abs(reading.bpm - 70), 3)
        self.assertGreaterEqual(reading.quality, 0.5)

    def test_a_reading_that_changes_its_mind_scores_low(self):
        first = mixed([(60, 1.0)], seconds=15.0)
        second = [(t + 15.0, r, g, b) for t, r, g, b in mixed([(120, 1.0)], seconds=15.0, seed=5)]
        reading = rppg.consensus(first + second)
        self.assertTrue(reading is None or reading.quality < 0.8)


class HysteresisTests(unittest.TestCase):
    def test_a_short_blip_does_not_move_the_shown_rate(self):
        # From the owner's live run: 62 steady, then three readings at 44, then back to 62.
        heart = live.Heart()
        shown = []
        for t, bpm in enumerate([62, 62, 62, 63, 63, 44, 44, 44, 62, 62]):
            heart.add(t * 2, bpm, 0.3)
            shown.append(heart.bpm(t * 2))
        self.assertEqual([value for value in shown if value is not None and value < 55], [])

    def test_a_real_change_comes_through(self):
        heart = live.Heart()
        for t, bpm in enumerate([62, 62, 62, 62, 80, 80, 80, 80, 80]):
            heart.add(t * 2, bpm, 0.3)
        self.assertEqual(heart.bpm(16), 80)
