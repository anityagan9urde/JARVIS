import sqlite3
import time
import unittest

import support  # noqa: F401  (puts the worker on the path)
from contextlib import contextmanager

from app import vault
from app.health import store
from app.health.module import HealthModule


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def body(**values):
    base = {"kind": "body", "face": True, "eyes_closed_s": 0.0, "still_s": 0.0, "perclos": 0.0, "yawns": 0, "long_closures": 0,
            "blink_rate": 15.0, "gaze_on": 0.0, "away_hold_s": 0.0, "brow": 0.0, "press": 0.0, "pitch": 0.0}
    base.update(values)
    return base


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        vault.setup(self.connection)
        store.setup(self.connection)
        self.connection.execute("CREATE TABLE events (id TEXT, kind TEXT, summary TEXT, created_at TEXT)")
        self.clock = Clock()
        self.confirm = []
        self.measure = []

        @contextmanager
        def connect():
            yield self.connection
            self.connection.commit()

        self.connect = connect
        self.health = HealthModule(connect, clock=self.clock, confirm_fall=lambda source="desk": self.confirm.pop(0) if self.confirm else None,
                                   measure_pulse=self.measure.append, run=lambda work: work())

    def feed(self, seconds, step=5.0, **values):
        end = self.clock.now + seconds
        while self.clock.now < end:
            self.clock.now += step
            self.health.on_perception("body", body(**values))
            self.health.tick()

    def test_sitting_nudge_is_stored_and_waits_for_the_interface(self):
        self.feed(50 * 60 + 10)
        nudges = self.health.snapshot()["nudges"]
        self.assertEqual([n["check"] for n in nudges], ["sitting"])
        self.health.ack(nudges[0]["id"])
        self.assertEqual(self.health.snapshot()["nudges"], [])
        count = self.connection.execute("SELECT COUNT(*) FROM health_events WHERE kind = 'nudge'").fetchone()[0]
        self.assertEqual(count, 1)

    def test_a_switched_off_check_stays_quiet(self):
        with self.connect() as connection:
            self.health.save_settings(connection, {"checks": {"sitting": False}})
        self.feed(50 * 60 + 10)
        self.assertEqual(self.health.snapshot()["nudges"], [])

    def test_global_limit_of_one_nudge_per_five_minutes(self):
        self.feed(20 * 60 + 10, gaze_on=0.95)  # eye strain fires
        self.feed(2 * 60, gaze_on=0.95, perclos=0.4)  # drowsy would fire, but too soon
        self.assertEqual([n["check"] for n in self.health.snapshot()["nudges"]], ["eyestrain"])
        self.feed(4 * 60, gaze_on=0.95, perclos=0.4)
        self.assertEqual([n["check"] for n in self.health.snapshot()["nudges"]], ["eyestrain", "drowsy"])

    def test_cooldown_survives_a_new_module(self):
        self.feed(20 * 60 + 10, gaze_on=0.95)
        fired_at = self.health.snapshot()["nudges"][0]["at"]
        again = HealthModule(self.connect, clock=self.clock, run=lambda work: work())
        again.snapshot()
        self.assertAlmostEqual(again.checks["eyestrain"].next_at, fired_at + again.checks["eyestrain"].cooldown_s)
        self.assertEqual(again._last_nudge, fired_at)

    def test_keep_me_awake_alarm_and_clearing(self):
        with self.connect() as connection:
            self.health.save_settings(connection, {"keep_awake": True})
        self.feed(5, eyes_closed_s=35, still_s=20)
        alarm = self.health.snapshot()["alarm"]
        self.assertEqual(alarm["reason"], "asleep")
        self.feed(10, eyes_closed_s=0)
        self.assertIsNone(self.health.snapshot()["alarm"])

    def test_not_armed_means_no_alarm(self):
        self.feed(10, eyes_closed_s=60, still_s=60)
        self.assertIsNone(self.health.snapshot()["alarm"])

    def test_schedule_arms_the_alarm(self):
        hour = time.localtime(self.clock.now).tm_hour
        with self.connect() as connection:
            self.health.save_settings(connection, {"schedule": {"start": f"{hour:02d}:00", "end": f"{(hour + 1) % 24:02d}:00"}})
        self.assertTrue(self.health.snapshot()["armed"])

    def test_stop_alarm_by_hand(self):
        with self.connect() as connection:
            self.health.save_settings(connection, {"keep_awake": True})
        self.feed(5, eyes_closed_s=35, still_s=20)
        self.health.stop_alarm()
        self.assertIsNone(self.health.snapshot()["alarm"])
        self.feed(10, eyes_closed_s=45, still_s=30)  # still asleep: a hand stop means quiet for a while
        self.assertIsNone(self.health.snapshot()["alarm"])

    def test_watching_stopping_resets_presence(self):
        self.feed(40 * 60)
        self.clock.now += 20
        self.health.tick()
        self.assertFalse(self.health.snapshot()["present"])

    def _fall(self):
        from app.health.base import Signal

        self.health._signal("fall", Signal("fall", "A fast drop, then still"), self.clock.now)

    def test_fall_ruled_out_by_the_model(self):
        self.confirm.append(False)
        self._fall()
        self.assertIsNone(self.health.snapshot()["fall"])
        self.assertIsNone(self.health.snapshot()["alarm"])

    def test_covering_the_desk_lens_is_not_a_fall(self):
        def pose(y):
            return {"kind": "pose", "visible": True, "points": {"l_shoulder": [0.4, y, 0.9], "r_shoulder": [0.6, y, 0.9]}}

        self.health.on_perception("pose", pose(0.35))
        self.clock.now += 0.5
        self.health.on_perception("pose", pose(0.7))           # the hand reaching up drags the estimate down
        self.clock.now += 1.0
        self.health.on_perception("sight", {"kind": "sight", "blind": True})
        for _ in range(30):
            self.clock.now += 1.0
            self.health.on_perception("pose", {"kind": "pose", "visible": False, "points": {}})
            self.health.tick()
        self.assertIsNone(self.health.snapshot()["fall"])
        self.assertTrue(self.health.snapshot()["cameras"]["desk_covered"])
        texts = [row[0] for row in self.connection.execute("SELECT text FROM health_events WHERE check_name = 'fall'")]
        self.assertIn("The desk camera was covered.", texts)

    def test_the_investigation_trail_is_kept(self):
        from app.health.investigate import Finding

        self.confirm.append(Finding(False, ["No keyboard or mouse for 40 seconds.", "The room camera turned to the desk and saw you sitting or standing normally."]))
        self._fall()
        self.assertIsNone(self.health.snapshot()["fall"])
        texts = [row[0] for row in self.connection.execute("SELECT text FROM health_events WHERE check_name = 'fall' ORDER BY rowid")]
        self.assertEqual(texts[-1], "The room camera turned to the desk and saw you sitting or standing normally.")

    def test_an_unsure_investigation_asks_and_says_why(self):
        from app.health.investigate import Finding

        self.confirm.append(Finding(None, ["The desk webcam is covered, so it cannot help.", "Nothing could confirm you are all right, so I will ask."]))
        self._fall()
        fall = self.health.snapshot()["fall"]
        self.assertEqual(fall["stage"], "asking")
        self.assertEqual(len(fall["trail"]), 2)

    def test_fall_unanswered_raises_the_alarm(self):
        self.confirm.append(True)
        self._fall()
        self.assertEqual(self.health.snapshot()["fall"]["stage"], "asking")
        self.clock.now += 31
        self.health.tick()
        self.assertEqual(self.health.snapshot()["alarm"]["reason"], "fall")

    def test_fall_answered_by_voice(self):
        self.confirm.append(None)  # the model could not say: ask anyway
        self._fall()
        self.assertFalse(self.health.reply("what's the weather"))
        self.assertTrue(self.health.reply("I'm okay, thanks"))
        self.clock.now += 40
        self.health.tick()
        self.assertIsNone(self.health.snapshot()["alarm"])

    def test_fall_answered_by_coming_back(self):
        self.confirm.append(True)
        self._fall()
        self.feed(5, face=True)
        self.assertIsNone(self.health.snapshot()["fall"])

    def test_pulse_readings_kept_only_when_good(self):
        with self.connect() as connection:
            self.health.save_settings(connection, {"checks": {"vitals": True}})
        self.health.on_perception("vitals", {"kind": "vitals", "bpm": 71.4, "quality": 0.8, "seconds": 30})
        self.health.on_perception("vitals", {"kind": "vitals", "bpm": 140.0, "quality": 0.1, "seconds": 30})
        self.health.on_perception("vitals", {"kind": "vitals", "bpm": None, "quality": 0.0, "seconds": 2})
        rows = self.connection.execute("SELECT value FROM health_readings WHERE metric = 'pulse'").fetchall()
        self.assertEqual([round(row[0]) for row in rows], [71])
        self.assertEqual(round(self.health.snapshot()["pulse"]["bpm"]), 71)

    def test_vitals_off_by_default_and_asks_for_bursts_when_on(self):
        self.feed(25 * 60, still_s=30)
        self.assertEqual(self.measure, [])
        with self.connect() as connection:
            self.health.save_settings(connection, {"checks": {"vitals": True}})
        self.feed(30, still_s=30)
        self.assertEqual(len(self.measure), 1)

    def test_minute_readings_feed_the_trends(self):
        self.feed(5 * 60, blink_rate=12.0)
        trends = self.health.trends(days=3)
        today = trends[-1]
        self.assertGreaterEqual(today["sitting_minutes"], 4)
        self.assertIsNotNone(today["first_seen"])

    def test_export_and_wipe_touch_only_health(self):
        self.connection.execute("INSERT INTO events VALUES ('x', 'note', 'keep me', 'now')")
        self.feed(50 * 60 + 10)
        exported = self.health.export()
        self.assertTrue(exported["readings"])
        self.assertTrue(exported["events"])
        self.health.wipe()
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM health_readings").fetchone()[0], 0)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM health_events").fetchone()[0], 0)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)

    def test_air_nudge_needs_the_owner_present(self):
        self.health.on_air(170)
        self.assertEqual(self.health.snapshot()["nudges"], [])
        self.feed(10)
        self.health.on_air(170)
        self.assertEqual([n["check"] for n in self.health.snapshot()["nudges"]], ["air"])


class RoomFallTests(unittest.TestCase):
    """The room camera sees falls the desk webcam cannot: the same check runs on its pose."""

    setUp = ModuleTests.setUp

    def room_pose(self, shoulder_y, visible=True):
        points = {"l_shoulder": [0.4, shoulder_y, 0.99], "r_shoulder": [0.6, shoulder_y, 0.99]}
        return {"kind": "pose", "visible": visible, "points": points if visible else {}}

    def test_a_fall_seen_by_the_room_camera(self):
        self.confirm.append(True)
        self.health.on_room("presence", {"kind": "presence", "face": False, "faces": 0})
        for _ in range(6):
            self.clock.now += 0.5
            self.health.on_room("pose", self.room_pose(0.4))
        self.clock.now += 0.5
        self.health.on_room("pose", self.room_pose(0.85))
        for _ in range(24):
            self.clock.now += 0.5
            self.health.on_room("pose", self.room_pose(0.86))
        self.assertEqual(self.health.snapshot()["fall"]["stage"], "asking")

    def test_sitting_down_in_view_of_the_room_camera_is_not_a_fall(self):
        self.health.on_room("presence", {"kind": "presence", "face": True, "faces": 1})
        for _ in range(6):
            self.clock.now += 0.5
            self.health.on_room("pose", self.room_pose(0.4))
        for _ in range(26):
            self.clock.now += 0.5
            self.health.on_room("pose", self.room_pose(0.86))
        self.assertIsNone(self.health.snapshot()["fall"])

    def test_the_room_fall_check_follows_the_fall_switch(self):
        with self.connect() as connection:
            self.health.save_settings(connection, {"checks": {"fall": False}})
        self.confirm.append(True)
        for _ in range(6):
            self.clock.now += 0.5
            self.health.on_room("pose", self.room_pose(0.4))
        for _ in range(26):
            self.clock.now += 0.5
            self.health.on_room("pose", self.room_pose(0.86))
        self.assertIsNone(self.health.snapshot()["fall"])
