import unittest
from types import SimpleNamespace

import numpy as np

import support  # noqa: F401  (puts the worker on the path)

from app.perception import child

FRAME = np.full((480, 640, 3), 120, dtype=np.uint8)


def seen(x=270, y=150, w=100):
    return SimpleNamespace(face_count=1, bbox=(x, y, w, w))


GONE = SimpleNamespace(face_count=0, bbox=None)


def burst(seconds=10.0):
    return {"until": seconds, "samples": [], "centre": None, "lost": None}


class PulseBurstTests(unittest.TestCase):
    def run_frames(self, pulse, observations, fps=30.0):
        for index, observation in enumerate(observations):
            result = child._pulse_step(pulse, FRAME, observation, index / fps)
            if result is not None:
                return result, index
        return None, len(observations)

    def test_one_odd_frame_is_skipped_not_fatal(self):
        frames = [seen()] * 60 + [seen(x=420)] + [seen()] * 60
        result, _ = self.run_frames(burst(), frames)
        self.assertIsNone(result)

    def test_an_odd_first_frame_does_not_spoil_the_reading(self):
        frames = [seen(x=420)] + [seen()] * 120
        result, _ = self.run_frames(burst(), frames)
        self.assertIsNone(result)

    def test_shifting_once_re_centres_and_carries_on(self):
        frames = [seen()] * 60 + [seen(x=430)] * 60
        result, _ = self.run_frames(burst(), frames)
        self.assertIsNone(result)

    def test_moving_again_and_again_stops_the_reading(self):
        frames = [seen()] * 40 + [seen(x=430)] * 40 + [seen(x=270)] * 40 + [seen(x=430)] * 40 + [seen(x=270)] * 40
        result, index = self.run_frames(burst(seconds=20.0), frames)
        self.assertIsNotNone(result)
        self.assertIn("moved", result["detail"])

    def test_losing_the_face_for_three_seconds_stops_it(self):
        frames = [seen()] * 30 + [GONE] * 120
        result, _ = self.run_frames(burst(), frames)
        self.assertIn("lost sight", result["detail"])

    def test_the_end_reports_a_result(self):
        frames = [seen()] * 320
        result, _ = self.run_frames(burst(seconds=10.0), frames)
        self.assertEqual(result["kind"], "vitals")
        self.assertGreater(result["fps"], 25)


class QuietEmotionSessionTests(unittest.TestCase):
    def test_one_thread_and_no_spinning(self):
        options = child.quiet_session_options()
        self.assertEqual(options.intra_op_num_threads, 1)
        self.assertEqual(options.inter_op_num_threads, 1)
        self.assertEqual(options.get_session_config_entry("session.intra_op.allow_spinning"), "0")
