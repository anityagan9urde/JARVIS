import math
import random
import unittest

import support  # noqa: F401  (puts the worker on the path)

from app.health import rppg


def samples(bpm, seconds=30.0, fps=30.0, noise=0.4, seed=1):
    rng = random.Random(seed)
    out = []
    for index in range(int(seconds * fps)):
        t = index / fps
        pulse = math.sin(2 * math.pi * bpm / 60.0 * t)
        light = 3.0 * math.sin(2 * math.pi * 0.1 * t)  # slow lighting drift, the same in every channel
        out.append((t, 150 + light + 0.3 * pulse + rng.gauss(0, noise), 110 + light + 1.0 * pulse + rng.gauss(0, noise),
                    90 + light + 0.2 * pulse + rng.gauss(0, noise)))
    return out


class PulseTests(unittest.TestCase):
    def test_finds_the_pulse_in_a_clean_signal(self):
        for bpm in (55, 72, 96, 130):
            reading = rppg.estimate(samples(bpm))
            self.assertIsNotNone(reading, bpm)
            self.assertLess(abs(reading.bpm - bpm), 3.0, (bpm, reading))
            self.assertGreater(reading.quality, 0.5)

    def test_noise_alone_scores_low(self):
        rng = random.Random(3)
        noise = [(i / 30.0, 150 + rng.gauss(0, 2), 110 + rng.gauss(0, 2), 90 + rng.gauss(0, 2)) for i in range(900)]
        reading = rppg.estimate(noise)
        self.assertTrue(reading is None or reading.quality < rppg.MIN_QUALITY)

    def test_too_short_or_too_sparse_gives_nothing(self):
        self.assertIsNone(rppg.estimate(samples(72, seconds=5)))
        self.assertIsNone(rppg.estimate(samples(72, fps=6)))
        self.assertIsNone(rppg.estimate([]))

    def test_uneven_frame_times_still_work(self):
        rng = random.Random(9)
        uneven = [(t + rng.uniform(-0.008, 0.008), r, g, b) for t, r, g, b in samples(80, fps=25)]
        reading = rppg.estimate(uneven)
        self.assertIsNotNone(reading)
        self.assertLess(abs(reading.bpm - 80), 3.0)
