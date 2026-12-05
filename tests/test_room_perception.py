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

from test_perception_process import FakeCamera, World, wait_for


class RoomProfileTests(unittest.TestCase):
    def setUp(self):
        path = support.temp_path(f"room-{uuid.uuid4().hex}.sqlite3")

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
        self.events = []
        self.greetings = []
        FakeCamera.opened = FakeCamera.released = 0
        self.room = manager.Perception(
            connect, config=lambda: {"camera_index": 0, "fps": 40, "models": {}, "data": {}, "retry_s": 0.2, "profile": "room"},
            greeter=lambda away: self.greetings.append(away) or "hello", runner="thread", parts=self.world.parts,
            settings_key="room.perception", track_presence=False,
        )
        self.room.listeners.append(lambda kind, payload: self.events.append(payload))

    def tearDown(self):
        self.room.stop()

    def start(self):
        with self.connect() as connection:
            self.room.set_enabled(connection, True)
        self.room.start()

    def kinds(self):
        return {event["kind"] for event in self.events}

    def test_room_profile_sends_presence_pose_and_motion_but_no_mood(self):
        self.start()
        self.assertTrue(wait_for(lambda: {"pose", "motion", "presence"} <= self.kinds(), seconds=6))
        time.sleep(0.4)
        self.assertNotIn("mood", self.kinds())
        self.assertNotIn("body", self.kinds())

    def test_its_settings_are_its_own(self):
        self.start()
        with self.connect() as connection:
            self.assertTrue(manager.load_settings(connection, "room.perception")["enabled"])
            self.assertFalse(manager.load_settings(connection)["enabled"])

    def test_the_room_camera_never_greets(self):
        self.start()
        self.assertTrue(wait_for(lambda: "presence" in self.kinds(), seconds=6))
        time.sleep(0.3)
        self.assertEqual(self.greetings, [])
        self.assertIsNone(self.room.snapshot()["greeting"])


class MotionTests(unittest.TestCase):
    def test_motion_level_and_where_it_is(self):
        meter = child.MotionMeter()
        still = np.zeros((360, 640, 3), dtype=np.uint8)
        self.assertIsNone(meter.update(still))
        self.assertEqual(meter.update(still), (0.0, None))
        moving = still.copy()
        moving[100:260, 480:600] = 255  # something appears on the right of the picture
        level, x = meter.update(moving)
        self.assertGreater(level, 0.02)
        self.assertGreater(x, 0.7)


class FakeCapture:
    def __init__(self, frames, opened=True):
        self.frames = list(frames)
        self.opened = opened
        self.released = False

    def isOpened(self):
        return self.opened

    def set(self, *args):
        return True

    def read(self):
        if not self.frames:
            return False, None
        return True, self.frames.pop(0)

    def release(self):
        self.released = True


class StreamSourceTests(unittest.TestCase):
    def test_hands_over_the_newest_frame(self):
        frames = [np.full((4, 4, 3), value, dtype=np.uint8) for value in range(1, 30)]
        source = child.StreamSource("rtsp://u:p@192.168.1.13:554/stream2", capture_factory=lambda url: FakeCapture(frames))
        got = []
        self.assertTrue(wait_for(lambda: got.append(source.read()) or got[-1] is not None, seconds=3))
        self.assertGreater(int(got[-1][0, 0, 0]), 1)  # an older frame was replaced, not queued
        self.assertIsNone(source.read())  # each frame is handed over once
        source.release()

    def test_a_dead_stream_reconnects_and_never_shows_the_password(self):
        opened = []

        def factory(url):
            opened.append(url)
            return FakeCapture([], opened=len(opened) > 1)

        source = child.StreamSource("rtsp://jarvis:secret@192.168.1.13:554/stream2", capture_factory=factory, retry_s=0.1)
        self.assertTrue(wait_for(lambda: len(opened) >= 2, seconds=3))
        self.assertNotIn("secret", source.describe())
        self.assertIn(source.status, ("ok", "reconnecting", "unavailable"))
        source.release()


if __name__ == "__main__":
    unittest.main()
