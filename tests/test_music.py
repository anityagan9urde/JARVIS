import json
import shutil
import sqlite3
import unittest
import uuid
from contextlib import contextmanager

import support
from app import egress, vault
from app.music import host as music


class FakeService:
    def __init__(self):
        from moodmusic.spotify.client import Device

        self.calls = []
        self.pb = None
        self.devs = [Device("pc", "This PC", "Computer", True)]

    def _do(self, name, *args):
        self.calls.append((name, *args))

    def playback(self):
        self._do("playback")
        return self.pb

    def play(self, uri, device_id=None):
        from moodmusic.spotify.client import PlaybackInfo

        self._do("play", uri, device_id)
        self.pb = PlaybackInfo(uri, 0, 200_000, True, device_id or "pc")

    def devices(self):
        self._do("devices")
        return self.devs

    def queue(self, uri):
        self._do("queue", uri)

    def pause(self):
        self._do("pause")

    def resume(self):
        self._do("resume")

    def next(self):
        self._do("next")

    def previous(self):
        self._do("previous")


def make_old_app(folder):
    """A folder laid out like the standalone Mood Music app's, with a sorted library."""
    from moodmusic.mood.groups import MoodGroup
    from moodmusic.music.library import Song, SongLibrary

    folder.mkdir(parents=True, exist_ok=True)
    library = SongLibrary(folder / "library.db")
    songs = [Song(f"spotify:track:{group.value}{n}", f"{group.value.title()} song {n}", "Artist", None, group)
             for group in (MoodGroup.FOCUS, MoodGroup.CHILL, MoodGroup.UPBEAT, MoodGroup.PROFOUND) for n in range(4)]
    for song in songs:
        library.upsert(song) if hasattr(library, "upsert") else library.add(song)
    library.close() if hasattr(library, "close") else None
    (folder / "settings.json").write_text(json.dumps({"spotify_client_id": "client-123", "mode": "match", "setup_complete": True,
                                                     "switch_mode": "immediate", "sensitivity": "responsive"}), encoding="utf-8")
    (folder / "baseline.json").write_text("{}", encoding="utf-8")
    (folder / "signal_baselines.json").write_text("{}", encoding="utf-8")


class MusicTests(unittest.TestCase):
    def setUp(self):
        root = support.temp_path(f"music-{uuid.uuid4().hex}")
        self.old = root / "old"
        self.new = root / "new"
        make_old_app(self.old)
        database = root / "db.sqlite3"
        root.mkdir(parents=True, exist_ok=True)

        @contextmanager
        def connect():
            connection = sqlite3.connect(database)
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        self.connect = connect
        with connect() as connection:
            vault.setup(connection)
        self.service = FakeService()
        self.saved_hosts = set(egress.ALLOWED_HOSTS)
        self.music = music.MusicHost(connect, self.new, self.old, service_factory=lambda client_id: self.service,
                                     token_present=lambda: True, run_thread=False)

    def tearDown(self):
        self.music.stop()
        egress.ALLOWED_HOSTS.clear()
        egress.ALLOWED_HOSTS.update(self.saved_hosts)

    def enable(self):
        with self.connect() as connection:
            self.music.set_enabled(connection, True)
        self.music.start()

    def mood(self, state="focused"):
        from moodmusic.mood.states import FaceState
        from moodmusic.mood.tracker import FaceMood

        mood = FaceMood(FaceState(state), since=1.0, reason="eyes on screen")
        self.music.on_perception("mood", {"mood": mood, "view": {}})

    def test_migration_copies_once(self):
        copied = self.music.migrate()
        self.assertEqual(sorted(copied), ["baseline.json", "library.db", "settings.json", "signal_baselines.json"])
        (self.new / "settings.json").write_text(json.dumps({"spotify_client_id": "changed-in-jarvis"}), encoding="utf-8")
        self.assertEqual(self.music.migrate(), [])
        self.assertIn("changed-in-jarvis", (self.new / "settings.json").read_text(encoding="utf-8"))
        paths = self.music.data_paths()
        self.assertEqual(set(paths), {"baseline", "baselines", "corrections"})
        self.assertTrue(paths["baselines"].endswith("signal_baselines.json"))

    def test_migration_without_the_old_app(self):
        lonely = music.MusicHost(self.connect, self.new.parent / "fresh", None, service_factory=lambda c: self.service,
                                 token_present=lambda: True, run_thread=False)
        self.assertEqual(lonely.migrate(), [])

    def test_off_until_enabled_and_hosts_follow(self):
        self.music.start()
        self.assertFalse(self.music.status()["running"])
        self.mood()
        self.music.tick()
        self.assertEqual(self.service.calls, [])
        self.assertNotIn("api.spotify.com", egress.ALLOWED_HOSTS)
        self.enable()
        self.assertTrue(self.music.status()["running"])
        self.assertIn("api.spotify.com", egress.ALLOWED_HOSTS)
        self.assertIn("accounts.spotify.com", egress.ALLOWED_HOSTS)
        self.music.stop()
        self.assertNotIn("api.spotify.com", egress.ALLOWED_HOSTS)

    def test_a_mood_plays_a_song_from_the_library(self):
        self.enable()
        self.music.on_perception("presence", {"face": True, "faces": 1})
        self.mood("focused")
        for _ in range(4):
            self.music.tick()
        plays = [call for call in self.service.calls if call[0] == "play"]
        self.assertTrue(plays, self.service.calls)
        self.assertTrue(plays[0][1].startswith("spotify:track:"))
        status = self.music.status()
        self.assertIsNotNone(status["now"])
        self.assertIn("song", status["now"]["title"])
        self.assertTrue(status["now"]["reason"])
        self.assertEqual(status["mode"], "match")

    def test_controls(self):
        self.enable()
        self.mood()
        for _ in range(3):
            self.music.tick()
        before = len(self.service.calls)
        self.music.control("pause")
        self.music.control("skip")
        self.assertGreater(len(self.service.calls), before)
        with self.assertRaises(ValueError):
            self.music.control("explode")
        self.music.set_mode("lift")
        self.assertEqual(self.music.status()["mode"], "lift")
        self.assertEqual(json.loads((self.new / "settings.json").read_text(encoding="utf-8"))["mode"], "lift")
        with self.assertRaises(ValueError):
            self.music.set_mode("sideways")

    def test_corrections(self):
        forced = []
        self.music.force_mood = lambda state: forced.append(state)
        self.enable()
        self.music.not_how_i_feel("tired")
        self.assertEqual([state.value for state in forced], ["tired"])
        with self.assertRaises(ValueError):
            self.music.not_how_i_feel("ecstatic")
        with self.assertRaises(ValueError):
            self.music.wrong_vibe("nonsense")

    def test_devices(self):
        self.enable()
        self.assertEqual(self.music.devices(), [{"id": "pc", "name": "This PC", "type": "Computer", "active": True}])

    def test_logged_out_is_explained(self):
        self.music.token_present = lambda: False
        self.enable()
        status = self.music.status()
        self.assertFalse(status["logged_in"])
        self.assertIn("log in", status["message"].lower())

    def test_status_when_off(self):
        status = self.music.status()
        self.assertFalse(status["enabled"])
        self.assertIsNone(status["now"])


if __name__ == "__main__":
    unittest.main()
