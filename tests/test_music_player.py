import sqlite3
import unittest
import uuid
from contextlib import contextmanager

import support
from app import egress, vault
from app.music import host as music
from app.music.player import Player, PlayerError, kind_of
from test_music import FakeService, make_old_app


class FakeSpotipy:
    """The few spotipy calls the player makes, recording each one."""

    def __init__(self):
        self.calls = []
        self.playing = None
        self.devices_list = [{"id": "pc", "name": "This PC", "is_active": True}]

    def current_playback(self):
        self.calls.append(("current_playback",))
        return self.playing

    def search(self, q, type, limit):
        self.calls.append(("search", q))
        return {
            "tracks": {"items": [{"uri": "spotify:track:a1", "name": "Clair de Lune", "artists": [{"name": "Debussy"}],
                                  "album": {"images": [{"url": "https://i.scdn.co/image/big"}, {"url": "https://i.scdn.co/image/small"}]}}, None]},
            "playlists": {"items": [None, {"uri": "spotify:playlist:p1", "name": "Night focus", "owner": {"display_name": "Spotify"}, "images": []}]},
            "albums": {"items": []}, "artists": {"items": []},
        }

    def current_user_playlists(self, limit):
        return {"items": [{"uri": "spotify:playlist:mine", "name": "Mine", "tracks": {"total": 12}, "images": None}]}

    def devices(self):
        return {"devices": self.devices_list}

    def start_playback(self, device_id=None, uris=None, context_uri=None):
        self.calls.append(("start_playback", device_id, uris, context_uri))

    def pause_playback(self):
        self.calls.append(("pause_playback",))

    def next_track(self):
        self.calls.append(("next_track",))

    def previous_track(self):
        self.calls.append(("previous_track",))

    def shuffle(self, state):
        self.calls.append(("shuffle", state))

    def transfer_playback(self, device_id, force_play):
        self.calls.append(("transfer_playback", device_id))

    def volume(self, level):
        self.calls.append(("volume", level))


class FakeClient:
    """Stands in for Mood Music's SpotifyService: same sp attribute and _call wrapper."""

    def __init__(self, sp, error=None):
        self.sp, self.error = sp, error

    def _call(self, fn, *args, **kwargs):
        if self.error is not None:
            raise self.error
        return fn(*args, **kwargs)


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.sp = FakeSpotipy()
        self.fetched = []
        self.saved_hosts = set(egress.ALLOWED_HOSTS)

        def fetch(url):
            self.fetched.append(url)
            return b"\x89PNG", "image/png"

        self.player = Player(support.temp_path("player"), service_factory=lambda cid: FakeClient(self.sp), client_id=lambda: "client-1", fetch=fetch)

    def tearDown(self):
        egress.ALLOWED_HOSTS.clear()
        egress.ALLOWED_HOSTS.update(self.saved_hosts)

    def test_search_gives_plain_entries_and_skips_gaps(self):
        found = self.player.search("  debussy ")
        self.assertEqual(self.sp.calls[0], ("search", "debussy"))
        self.assertEqual(found["tracks"], [{"uri": "spotify:track:a1", "title": "Clair de Lune", "detail": "Debussy", "art": "https://i.scdn.co/image/small"}])
        self.assertEqual(found["playlists"][0]["detail"], "by Spotify")
        self.assertIsNone(found["playlists"][0]["art"])
        self.assertEqual(self.player.search("   ")["tracks"], [])

    def test_spotify_is_allowed_only_once_used(self):
        self.player.search("x")
        self.assertIn("api.spotify.com", egress.ALLOWED_HOSTS)
        self.assertTrue(self.player.used)

    def test_a_track_plays_as_itself_and_a_playlist_as_a_context(self):
        self.player.play("spotify:track:a1")
        self.player.play("spotify:playlist:p1")
        self.assertEqual(self.sp.calls[-2], ("start_playback", None, ["spotify:track:a1"], None))
        self.assertEqual(self.sp.calls[-1], ("start_playback", None, None, "spotify:playlist:p1"))

    def test_with_no_active_device_it_wakes_the_first_one(self):
        self.sp.devices_list = [{"id": "phone", "name": "Phone", "is_active": False}]
        self.player.play("spotify:album:x")
        self.assertEqual(self.sp.calls[-1][1], "phone")

    def test_with_no_device_at_all_it_says_open_spotify(self):
        self.sp.devices_list = []
        with self.assertRaises(PlayerError) as caught:
            self.player.play("spotify:track:a1")
        self.assertIn("Open Spotify", str(caught.exception))

    def test_only_spotify_addresses_play(self):
        for bad in ("https://evil.example/x", "spotify:episode:1", "spotify:track:", "track:1"):
            with self.assertRaises(PlayerError, msg=bad):
                kind_of(bad)

    def test_toggle_pauses_when_playing_and_plays_when_paused(self):
        self.sp.playing = {"is_playing": True, "item": {}}
        self.player.control("toggle")
        self.assertEqual(self.sp.calls[-1], ("pause_playback",))
        self.sp.playing = {"is_playing": False, "item": {}}
        self.player.control("toggle")
        self.assertEqual(self.sp.calls[-1][0], "start_playback")

    def test_volume_is_clamped_and_shuffle_switches(self):
        self.player.control("volume", 140)
        self.player.control("shuffle_on")
        self.assertEqual(self.sp.calls[-2:], [("volume", 100), ("shuffle", True)])
        with self.assertRaises(PlayerError):
            self.player.control("volume")

    def test_now_playing_with_art_as_a_data_address(self):
        self.sp.playing = {"is_playing": True, "progress_ms": 1000, "shuffle_state": False,
                           "device": {"name": "This PC", "volume_percent": 40}, "context": {"uri": "spotify:playlist:p1"},
                           "item": {"name": "Clair de Lune", "uri": "spotify:track:a1", "duration_ms": 300000, "artists": [{"name": "Debussy"}],
                                    "album": {"name": "Suite", "images": [{"url": "https://i.scdn.co/image/big"}, {"url": "https://i.scdn.co/image/mid"}]}}}
        now = self.player.now()
        self.assertEqual((now["title"], now["artist"], now["device"], now["volume"]), ("Clair de Lune", "Debussy", "This PC", 40))
        self.assertTrue(now["art"].startswith("data:image/png;base64,"))
        self.player.now()
        self.assertEqual(self.fetched, ["https://i.scdn.co/image/mid"])   # kept, not fetched twice

    def test_art_is_fetched_only_from_spotifys_image_host(self):
        self.assertIsNone(self.player.art("https://evil.example/i.png"))
        self.assertIsNone(self.player.art("http://i.scdn.co/image/x"))
        self.assertEqual(self.fetched, [])

    def test_errors_read_plainly(self):
        from moodmusic.spotify.client import AuthRequired, NoActiveDevice, NotPremium

        for error, words in ((AuthRequired("x"), "Log in"), (NotPremium("x"), "Premium"), (NoActiveDevice("x"), "Open Spotify")):
            player = Player(support.temp_path("p2"), service_factory=lambda cid, e=error: FakeClient(self.sp, e), client_id=lambda: "c")
            with self.assertRaises(PlayerError) as caught:
                player.control("pause")
            self.assertIn(words, str(caught.exception))

    def test_no_spotify_app_set_up(self):
        player = Player(support.temp_path("p3"), service_factory=lambda cid: FakeClient(self.sp), client_id=lambda: None)
        with self.assertRaises(PlayerError) as caught:
            player.playlists()
        self.assertIn("Mood Music app", str(caught.exception))


class WithMoodMusicTests(unittest.TestCase):
    """The plain player and mood music share Spotify: choosing a song makes mood music step aside."""

    def setUp(self):
        root = self.root = support.temp_path(f"music-player-{uuid.uuid4().hex}")
        make_old_app(root / "old")
        root.mkdir(parents=True, exist_ok=True)

        @contextmanager
        def connect():
            connection = sqlite3.connect(root / "db.sqlite3")
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        self.connect = connect
        with connect() as connection:
            vault.setup(connection)
        self.saved_hosts = set(egress.ALLOWED_HOSTS)
        self.sp = FakeSpotipy()
        self.player = Player(root / "new", service_factory=lambda cid: FakeClient(self.sp), client_id=lambda: "client-1", fetch=lambda url: (b"", "image/png"))
        self.service = FakeService()
        self.music = music.MusicHost(connect, root / "new", root / "old", service_factory=lambda cid: self.service,
                                     token_present=lambda: True, run_thread=False, player=self.player)

    def tearDown(self):
        self.music.stop()
        egress.ALLOWED_HOSTS.clear()
        egress.ALLOWED_HOSTS.update(self.saved_hosts)

    def enable(self):
        with self.connect() as connection:
            self.music.set_enabled(connection, True)
        self.music.start()

    def test_the_player_works_with_mood_music_off(self):
        self.music.play("spotify:track:a1")
        self.music.player_control("next")
        self.assertEqual(self.sp.calls[-1], ("next_track",))
        status = self.music.player_status()
        self.assertFalse(status["mood"]["running"])
        self.assertIsNone(status["now"])

    def test_choosing_a_song_stops_mood_music_choosing(self):
        self.enable()
        self.assertTrue(self.music.choosing())
        self.music.play("spotify:playlist:p1")
        self.assertFalse(self.music.choosing())
        self.assertTrue(self.music.player_status()["mood"]["running"])

    def test_while_mood_music_chooses_skip_goes_through_it(self):
        self.enable()
        self.music.player_control("next")
        self.assertNotIn(("next_track",), self.sp.calls)
        self.music.player_control("volume", 30)
        self.assertEqual(self.sp.calls[-1], ("volume", 30))

    def test_stopping_mood_music_keeps_spotify_reachable_for_the_player(self):
        self.enable()
        self.music.play("spotify:track:a1")
        self.music.stop()
        self.assertIn("api.spotify.com", egress.ALLOWED_HOSTS)

    def test_devices_work_with_mood_music_off(self):
        self.assertEqual(self.music.devices(), [{"id": "pc", "name": "This PC", "type": "", "active": True}])
        self.music.set_device("pc")
        self.assertEqual(self.sp.calls[-1], ("transfer_playback", "pc"))

    def test_the_player_finds_the_spotify_app_before_anything_else_has_started(self):
        fresh = music.MusicHost(self.connect, self.root / "fresh", self.root / "old", token_present=lambda: True, run_thread=False)
        self.assertEqual(fresh.player.client_id(), "client-123")

    def test_not_logged_in_means_no_spotify_calls(self):
        self.music.token_present = lambda: False
        status = self.music.player_status()
        self.assertFalse(status["logged_in"])
        self.assertEqual(self.sp.calls, [])


if __name__ == "__main__":
    unittest.main()
