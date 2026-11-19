import random
import sqlite3
import threading
import time
import unittest
import uuid
from contextlib import contextmanager

import numpy as np

import support
from app import vault
from app.perception import child, manager

FRAME = np.zeros((48, 64, 3), dtype=np.uint8)


class FakeCamera:
    opened = 0
    released = 0

    def __init__(self, index):
        FakeCamera.opened += 1
        self.status = "ok"

    def read(self):
        return FRAME

    def release(self):
        FakeCamera.released += 1


class World:
    """What the fake camera sees, changeable while the loop runs."""

    def __init__(self):
        self.face = True
        self.who = "owner"
        self.crash_after = None
        self.frames = 0
        self.pose_broken = False
        self.dark = False
        self.covered = False
        self.camera_broken = False
        rng = random.Random(4)
        self.owner = [rng.gauss(0, 1) for _ in range(128)]
        self.stranger = [rng.gauss(0, 1) for _ in range(128)]

    def parts(self):
        world = self

        class Tracker:
            def process(self, frame, ts):
                from moodmusic.vision.types import FaceObservation

                world.frames += 1
                if world.crash_after is not None and world.frames > world.crash_after:
                    raise SystemExit("simulated native crash")
                if not world.face:
                    return FaceObservation(0)
                return FaceObservation(1, bbox=(16, 8, 24, 24), image_size=(64, 48))

            def close(self):
                pass

        class Emotion:
            def predict(self, face):
                from moodmusic.vision.types import EmotionReading

                return EmotionReading({"neutral": 1.0}, 0.1, 0.2)

        class Identity:
            def embed(self, frame):
                if not world.face:
                    return None
                base = world.owner if world.who == "owner" else world.stranger
                return [value + random.gauss(0, 0.2) for value in base]

        class Stage:
            def __init__(self, config):
                self.calls = 0

            def feed(self, obs, reading, t):
                from moodmusic.mood.states import FaceState
                from moodmusic.mood.tracker import FaceMood

                self.calls += 1
                if self.calls % 4 == 0:
                    return FaceMood(FaceState.FOCUSED, since=t, reason="eyes on screen, still")
                return None

            def calibrate(self, reading, t):
                return 1.0

            def force(self, state, t):
                from moodmusic.mood.tracker import FaceMood

                return FaceMood(state, since=t, reason="you said so")

            def save(self):
                pass

            def body(self, t):
                return {"face": False, "eyes_closed_s": 0.0, "still_s": 12.0, "perclos": 0.0, "yawns": 0, "long_closures": 0,
                        "blink_rate": 14.0, "gaze_on": 0.9, "away_hold_s": 0.0, "brow": 0.1, "press": 0.0, "pitch": -3.0}

        class Pose:
            def process(self, frame, ts):
                return {"visible": True, "points": {"nose": [0.5, 0.3, 0.99], "l_shoulder": [0.35, 0.55, 0.99], "r_shoulder": [0.65, 0.55, 0.99]}}

            def close(self):
                pass

        def pose(path):
            if world.pose_broken:
                raise RuntimeError("pose model failed to load")
            return Pose()

        def camera(index):
            if world.camera_broken:
                raise RuntimeError("camera busy")
            return FakeCamera(index)

        return child.Parts(
            camera=camera, tracker=lambda path: Tracker(), emotion=lambda path: Emotion(), identity=lambda paths: Identity(),
            stage=Stage, quality=lambda frame, obs: __import__("moodmusic.vision.types", fromlist=["QualityReport"]).QualityReport(not world.dark, None if not world.dark else "Too dark"),
            encode=lambda frame: b"\xff\xd8fake-jpeg", pose=pose, blind=lambda frame: world.covered,
        )


def wait_for(condition, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


class PerceptionTests(unittest.TestCase):
    def setUp(self):
        path = support.temp_path(f"perception-{uuid.uuid4().hex}.sqlite3")

        @contextmanager
        def connect():
            connection = sqlite3.connect(path)
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        self.connect = connect
        with connect() as connection:
            vault.setup(connection)
        self.world = World()
        self.greetings = []
        self.events = []
        self.clock = [10_000.0]
        FakeCamera.opened = FakeCamera.released = 0
        self.perception = manager.Perception(
            connect, config=lambda: {"camera_index": 1, "fps": 40, "models": {}, "data": {}, "retry_s": 0.2},
            greeter=lambda away: self.greetings.append(away) or f"Welcome back after {away}",
            runner="thread", parts=self.world.parts, clock=lambda: self.clock[0], restart_delays=(0.05, 0.05, 0.1),
        )
        self.perception.listeners.append(lambda kind, payload: self.events.append(kind))
        self.payloads = []
        self.perception.listeners.append(lambda kind, payload: self.payloads.append(payload))

    def tearDown(self):
        self.perception.stop()

    def start(self):
        with self.connect() as connection:
            self.perception.set_enabled(connection, True)
        self.perception.start()

    def test_starts_only_when_enabled_and_remembers_the_choice(self):
        self.perception.start()
        self.assertFalse(self.perception.snapshot()["running"])
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["running"]))
        with self.connect() as connection:
            self.assertTrue(manager.load_settings(connection)["enabled"])

    def test_events_flow(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["mood"] is not None))
        state = self.perception.snapshot()
        self.assertEqual(state["camera"], "ok")
        self.assertTrue(state["face"])
        self.assertEqual(state["mood"]["state"], "focused")
        self.assertEqual(state["mood"]["label"], "Focused")
        self.assertIn("still", state["mood"]["reason"])
        self.assertAlmostEqual(state["look"]["x"], 28 / 64, places=3)
        self.assertTrue(state["quality"]["ok"])
        self.assertIn("mood", self.events)

    def test_a_covered_lens_is_reported_once_it_holds(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok"))
        self.assertFalse(self.perception.snapshot()["blind"])
        self.world.covered = True
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["blind"], 4.0))
        self.world.covered = False
        self.assertTrue(wait_for(lambda: not self.perception.snapshot()["blind"], 4.0))
        self.assertEqual([p["blind"] for p in self.payloads if set(p) == {"kind", "blind"}], [True, False])

    def test_pause_releases_the_camera_and_resume_reopens_it(self):
        self.start()
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 1))
        self.perception.pause()
        self.assertTrue(wait_for(lambda: FakeCamera.released == 1))
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["paused"]))
        self.perception.resume()
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 2))
        self.assertFalse(self.perception.snapshot()["paused"])

    def test_frame_on_request(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok"))
        self.assertEqual(self.perception.frame(timeout=3), b"\xff\xd8fake-jpeg")

    def test_body_and_pose_reach_listeners(self):
        self.start()
        self.assertTrue(wait_for(lambda: "body" in self.events and "pose" in self.events, seconds=6))
        body = next(payload for payload in self.payloads if payload["kind"] == "body")
        self.assertEqual(body["blink_rate"], 14.0)
        pose = next(payload for payload in self.payloads if payload["kind"] == "pose")
        self.assertTrue(pose["visible"])
        self.assertIn("nose", pose["points"])

    def test_a_dark_room_still_counts_as_someone_at_the_desk(self):
        # Too dark to read the eyes is not the same as nobody there: presence comes from the face detector.
        self.world.dark = True
        self.start()
        self.assertTrue(wait_for(lambda: any(p.get("kind") == "body" for p in self.payloads), seconds=6))
        body = next(payload for payload in self.payloads if payload["kind"] == "body")
        self.assertTrue(body["face"])
        self.world.face = False
        self.assertTrue(wait_for(lambda: any(p.get("kind") == "body" and not p["face"] for p in self.payloads), seconds=6))

    def test_a_broken_pose_model_leaves_the_rest_working(self):
        self.world.pose_broken = True
        self.start()
        self.assertTrue(wait_for(lambda: "mood" in self.events and "body" in self.events, seconds=6))
        self.assertNotIn("pose", self.events)

    def test_pulse_burst_reports_back(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok"))
        self.assertTrue(self.perception.measure_pulse(0.6))
        self.assertTrue(self.perception.snapshot()["measuring"])
        self.assertTrue(wait_for(lambda: "vitals" in self.events, seconds=6))
        vitals = next(payload for payload in self.payloads if payload["kind"] == "vitals")
        self.assertIsNone(vitals["bpm"])  # half a second of black frames is not a pulse
        self.assertTrue(vitals["detail"])
        self.assertFalse(self.perception.snapshot()["measuring"])
        before = self.events.count("mood")
        self.assertTrue(wait_for(lambda: self.events.count("mood") > before))  # moods resume after the burst

    def test_frame_when_not_running(self):
        self.assertIsNone(self.perception.frame(timeout=0.2))

    def test_enrolment_then_recognition(self):
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok"))
        result = self.perception.enroll(seconds=0.5)
        self.assertTrue(result["ok"], result)
        self.assertTrue(self.perception.snapshot()["enrolled"])
        with self.connect() as connection:
            stored = vault.get(connection, manager.OWNER_KEY)
        self.assertGreaterEqual(len(stored), 3)
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["owner"] is True))
        self.world.who = "stranger"
        self.perception.recheck()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["owner"] is False))
        self.assertTrue(self.perception.snapshot()["someone_else"])

    def test_enrolment_without_a_face_fails_clearly(self):
        self.world.face = False
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok"))
        result = self.perception.enroll(seconds=0.3)
        self.assertFalse(result["ok"])
        self.assertIn("face", result["detail"].lower())

    def test_greeting_after_a_long_absence(self):
        with self.connect() as connection:
            vault.put(connection, manager.LAST_SEEN_KEY, self.clock[0] - 3 * 3600)
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["greeting"] is not None))
        greeting = self.perception.snapshot()["greeting"]
        self.assertEqual(self.greetings, [3 * 3600])
        self.assertIn("Welcome back", greeting["text"])
        self.perception.ack_greeting(greeting["id"])
        self.assertIsNone(self.perception.snapshot()["greeting"])
        time.sleep(0.3)
        self.assertEqual(len(self.greetings), 1)

    def test_no_greeting_for_a_stranger(self):
        with self.connect() as connection:
            vault.put(connection, manager.LAST_SEEN_KEY, self.clock[0] - 3 * 3600)
            vault.put(connection, manager.OWNER_KEY, [self.world.owner] * 3)
        self.world.who = "stranger"
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["owner"] is False))
        time.sleep(0.3)
        self.assertEqual(self.greetings, [])

    def test_camera_busy_is_reported_and_retried(self):
        self.world.camera_broken = True
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "unavailable"))
        self.world.camera_broken = False
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok", seconds=8))

    def test_crash_restarts(self):
        self.world.crash_after = 3
        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["crashes"] >= 1))
        self.world.crash_after = None
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["running"] and self.perception.snapshot()["camera"] == "ok"))

    def test_force_mood(self):
        from moodmusic.mood.states import FaceState

        self.start()
        self.assertTrue(wait_for(lambda: self.perception.snapshot()["camera"] == "ok"))
        self.perception.force_mood(FaceState.TIRED)
        self.assertTrue(wait_for(lambda: (self.perception.snapshot()["mood"] or {}).get("state") == "tired"))

    def test_stop_is_clean(self):
        self.start()
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 1))
        self.perception.stop()
        self.assertTrue(wait_for(lambda: FakeCamera.released == 1))
        self.assertFalse(self.perception.snapshot()["running"])
        self.assertFalse(any(thread.name.startswith("perception") and thread.is_alive() for thread in threading.enumerate()))


if __name__ == "__main__":
    unittest.main()
