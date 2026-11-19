import math
import sqlite3
import unittest
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np

import support  # noqa: F401  (puts the worker on the path)

from app import vault
from app.health import live, store
from app.health.module import HealthModule
from app.perception import child

FACE = SimpleNamespace(face_count=1, bbox=(270, 150, 100, 100))


def frame_at(t, bpm=72.0):
    """A face-coloured frame whose green channel carries a pulse, as skin does."""
    pulse = math.sin(2 * math.pi * bpm / 60.0 * t)
    image = np.empty((480, 640, 3), dtype=np.float32)
    image[..., 0] = 90 + 0.3 * pulse    # blue
    image[..., 1] = 110 + 1.2 * pulse   # green
    image[..., 2] = 150 + 0.4 * pulse   # red
    return image


class LiveSamplerTests(unittest.TestCase):
    def test_reports_the_pulse_every_two_seconds_once_it_has_enough(self):
        sampler = child.new_live_pulse()
        events = []
        for index in range(int(30 * 15)):
            t = index / 15.0
            event = child._live_step(sampler, frame_at(t), FACE, t)
            if event:
                events.append((t, event))
        self.assertTrue(events)
        self.assertGreaterEqual(events[0][0], child.LIVE_MIN_S - 0.1)
        gaps = [b[0] - a[0] for a, b in zip(events, events[1:])]
        self.assertTrue(all(1.9 <= gap <= 2.2 for gap in gaps), gaps)
        last = events[-1][1]
        self.assertEqual(last["kind"], "pulse_live")
        self.assertLess(abs(last["bpm"] - 72), 3)
        self.assertGreater(last["quality"], 0.5)

    def test_moving_starts_the_window_again(self):
        sampler = child.new_live_pulse()
        for index in range(200):
            child._live_step(sampler, frame_at(index / 15), FACE, index / 15)
        moved = SimpleNamespace(face_count=1, bbox=(420, 150, 100, 100))
        child._live_step(sampler, frame_at(200 / 15), moved, 200 / 15)
        self.assertLessEqual(len(sampler["samples"]), 1)

    def test_no_face_adds_nothing(self):
        sampler = child.new_live_pulse()
        self.assertIsNone(child._live_step(sampler, frame_at(0), SimpleNamespace(face_count=0, bbox=None), 0.0))
        self.assertEqual(len(sampler["samples"]), 0)


class SmoothingTests(unittest.TestCase):
    def test_settles_on_the_median_of_good_readings(self):
        heart = live.Heart()
        self.assertIsNone(heart.bpm(0.0))
        for t, bpm in ((0, 70), (2, 74), (4, 140), (6, 72)):
            heart.add(t, bpm, 0.8)
        self.assertEqual(heart.bpm(6.0), 72)  # the wild reading is left out of the agreeing ones

    def test_ignores_poor_and_impossible_readings(self):
        heart = live.Heart()
        heart.add(0, 72, 0.1)
        heart.add(1, 250, 0.9)
        heart.add(2, None, 0.0)
        self.assertIsNone(heart.bpm(2.0))

    def test_goes_quiet_when_readings_stop(self):
        heart = live.Heart()
        for t in (0, 2, 4):
            heart.add(t, 70, 0.8)
        self.assertEqual(heart.bpm(5.0), 70)
        self.assertIsNone(heart.bpm(40.0))

    def test_history_for_the_sparkline(self):
        heart = live.Heart()
        for t in range(0, 400, 2):
            heart.add(t, 70 + (t % 6), 0.8)
        history = heart.history(400.0)
        self.assertTrue(all(400 - at <= live.HISTORY_S for at, _ in history))
        self.assertGreater(len(history), 50)


class BodyStateTests(unittest.TestCase):
    def pose(self, shoulder_y, nose_y=None, visible=True):
        points = {"l_shoulder": [0.3, shoulder_y, 0.99], "r_shoulder": [0.7, shoulder_y, 0.99]}
        if nose_y is not None:
            points["nose"] = [0.5, nose_y, 0.99]
        return {"visible": visible, "points": points if visible else {}}

    def test_sitting_standing_and_away(self):
        self.assertEqual(live.body_state(True, self.pose(0.92, 0.6), seated_y=0.92), "sitting")
        self.assertEqual(live.body_state(False, self.pose(0.45, None), seated_y=0.92), "standing")
        self.assertEqual(live.body_state(False, None, seated_y=0.92), "away")
        self.assertEqual(live.body_state(False, self.pose(0.5, visible=False), seated_y=0.92), "away")

    def test_without_a_seated_baseline_a_face_means_sitting(self):
        self.assertEqual(live.body_state(True, self.pose(0.9, 0.6), seated_y=None), "sitting")
        self.assertEqual(live.body_state(True, None, seated_y=None), "sitting")


class ModuleLiveTests(unittest.TestCase):
    def setUp(self):
        import base64
        import os

        os.environ.setdefault("JARVIS_VAULT_KEY", base64.b64encode(os.urandom(32)).decode())
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        vault.setup(self.connection)
        store.setup(self.connection)
        self.now = [1_000_000.0]
        self.live_calls = []

        @contextmanager
        def connect():
            yield self.connection
            self.connection.commit()

        self.health = HealthModule(connect, clock=lambda: self.now[0], run=lambda work: work(), live_pulse=self.live_calls.append)

    def feed(self, kind, **event):
        self.health.on_perception(kind, {"kind": kind, **event})

    def body(self, **values):
        base = {"face": True, "eyes_closed_s": 0.0, "still_s": 3.0, "perclos": 0.01, "yawns": 0, "long_closures": 0,
                "blink_rate": 12.0, "gaze_on": 0.9, "away_hold_s": 0.0, "brow": 0.05, "press": 0.05, "pitch": 2.0, "readable": True}
        base.update(values)
        self.feed("body", **base)

    def test_the_live_view_brings_it_together(self):
        self.feed("mood", view={"state": "focused", "label": "Focused", "reason": "eyes on screen"})
        for second in range(12):
            self.now[0] += 1
            self.body()
            self.feed("pose", visible=True, points={"nose": [0.5, 0.6, 0.99], "l_shoulder": [0.3, 0.92, 0.99], "r_shoulder": [0.7, 0.92, 0.99]})
            if second % 2 == 0:
                self.feed("pulse_live", bpm=71.0 + second % 3, quality=0.8)
        view = self.health.live_view()
        self.assertEqual(view["mood"]["label"], "Focused")
        self.assertEqual(view["body"]["state"], "sitting")
        self.assertEqual(view["eyes"]["blink_rate"], 12.0)
        self.assertEqual(view["attention"], 90)
        self.assertIn(view["tension"], ("low", "some", "high"))
        self.assertTrue(70 <= view["heart"]["bpm"] <= 74)
        self.assertTrue(view["heart"]["history"])

    def test_averages_for_jarvis(self):
        for second in range(120):
            self.now[0] += 1
            self.body(blink_rate=10.0 if second < 60 else 14.0)
            if second % 2 == 0:
                self.feed("pulse_live", bpm=70.0, quality=0.8)
        averages = self.health.averages(minutes=10)
        self.assertEqual(averages["blink_rate"], 12.0)
        self.assertEqual(averages["heart_rate"], 70)
        self.assertEqual(averages["minutes"], 10)

    def test_keeping_the_page_open_keeps_the_pulse_running(self):
        self.health.keep_live()
        self.assertEqual(self.live_calls, [True])
        self.now[0] += 10
        self.health.keep_live()
        self.health.tick()
        self.assertEqual(self.live_calls, [True])
        self.now[0] += 30
        self.health.tick()
        self.assertEqual(self.live_calls, [True, False])

    def test_the_pulse_check_keeps_it_running_all_the_time(self):
        with self.health.connect() as connection:
            self.health.save_settings(connection, {"checks": {"vitals": True}})
        self.health.tick()
        self.assertEqual(self.live_calls[-1], True)
        self.now[0] += 120
        self.health.tick()
        self.assertEqual(self.live_calls[-1], True)

    def test_good_live_readings_are_kept_once_a_minute(self):
        for second in range(130):
            self.now[0] += 1
            self.body()
            if second % 2 == 0:
                self.feed("pulse_live", bpm=68.0, quality=0.8)
            self.health.tick()
        rows = self.connection.execute("SELECT value FROM health_readings WHERE metric = 'pulse'").fetchall()
        self.assertGreaterEqual(len(rows), 2)
        self.assertTrue(all(abs(row[0] - 68) < 1 for row in rows))
