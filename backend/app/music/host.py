"""Mood Music's engine, running inside JARVIS and fed by the perception process.

The engine is the standalone app's own: the same song groups, lift steps,
no-repeat rule and Spotify handling. JARVIS supplies the moods and the controls.
The engine is not thread-safe, so every call into it holds one lock.
"""
from __future__ import annotations

import logging
import random
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from .. import egress, vault
from .player import Player

log = logging.getLogger(__name__)

SETTINGS_KEY = "music.settings"
SPOTIFY_HOSTS = ("api.spotify.com", "accounts.spotify.com")
CARRIED_OVER = ("library.db", "settings.json", "baseline.json", "signal_baselines.json", "state_corrections.jsonl")
TICK_S = 1.0


def _default_service(client_id: str):
    from moodmusic.spotify.client import SpotifyService, make_spotify

    # A background thread: it may wait out Spotify's rate limit instead of failing.
    return SpotifyService(make_spotify(client_id), retry_429=True)


def _default_token_present() -> bool:
    from moodmusic.spotify.auth import KeyringCacheHandler

    return KeyringCacheHandler().get_cached_token() is not None


class MusicHost:
    def __init__(self, connect, folder: Path, old_folder: Path | None, service_factory: Callable | None = None,
                 token_present: Callable[[], bool] | None = None, run_thread: bool = True, player: Player | None = None):
        self.connect = connect
        self.folder = Path(folder)
        self.old_folder = Path(old_folder) if old_folder else None
        self.service_factory = service_factory or _default_service
        self.token_present = token_present or _default_token_present
        self.run_thread = run_thread
        self.force_mood: Callable | None = None
        self._lock = threading.RLock()
        self._engine = None
        self._settings = None
        self._library = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._login: dict = {"state": "idle", "detail": ""}
        # The player may be the first to need the Spotify app's settings, before mood music or watching has started.
        self.player = player or Player(self.folder, client_id=self._client_id)

    # ---------------------------------------------------------------- data

    def migrate(self) -> list[str]:
        """Copy the standalone app's library, settings and baselines the first time only."""
        self.folder.mkdir(parents=True, exist_ok=True)
        if self.old_folder is None or not self.old_folder.is_dir() or (self.folder / "library.db").exists():
            return []
        copied = []
        for name in CARRIED_OVER:
            source = self.old_folder / name
            if source.is_file() and not (self.folder / name).exists():
                shutil.copyfile(source, self.folder / name)
                copied.append(name)
        return copied

    def _client_id(self) -> str | None:
        from moodmusic.config import load_settings

        self.migrate()
        return load_settings(self.folder / "settings.json").spotify_client_id or None

    def data_paths(self) -> dict:
        return {
            "baseline": str(self.folder / "baseline.json"),
            "baselines": str(self.folder / "signal_baselines.json"),
            "corrections": str(self.folder / "state_corrections.jsonl"),
        }

    def sensitivity(self) -> str:
        from moodmusic.config import load_settings

        try:
            return load_settings(self.folder / "settings.json").sensitivity
        except Exception:
            return "normal"

    # ---------------------------------------------------------------- on and off

    def is_enabled(self, connection) -> bool:
        return bool((vault.get(connection, SETTINGS_KEY, {}) or {}).get("enabled"))

    def set_enabled(self, connection, enabled: bool) -> None:
        vault.put(connection, SETTINGS_KEY, {"enabled": bool(enabled)})

    def start(self) -> None:
        with self.connect() as connection:
            if not self.is_enabled(connection):
                return
        with self._lock:
            if self._engine is not None:
                return
            self.migrate()
            from moodmusic.app.engine import Engine
            from moodmusic.config import load_settings
            from moodmusic.music.library import SongLibrary
            from moodmusic.music.selector import SongSelector

            for host in SPOTIFY_HOSTS:
                egress.allow(host)
            egress.guard_requests()
            settings = load_settings(self.folder / "settings.json")
            library = SongLibrary(self.folder / "library.db")
            selector = SongSelector(library, random.Random(), cooldown_s=lambda: settings.no_repeat_hours * 3600)
            self._settings, self._library = settings, library
            self._engine = Engine(self.service_factory(settings.spotify_client_id), selector, settings, time.monotonic, random.Random(),
                                  force_mood=lambda state: self.force_mood(state) if self.force_mood else None)
        if self.run_thread:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="music-engine", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=5)
        with self._lock:
            self._thread = None
            if self._library is not None:
                try:
                    self._library.close()
                except Exception:
                    log.exception("Closing the song library failed")
            self._engine = self._library = None
            if not self.player.used:   # the plain player still needs Spotify after mood music stops
                for host in SPOTIFY_HOSTS:
                    egress.ALLOWED_HOSTS.discard(host)

    def _run(self) -> None:
        while not self._stop.wait(TICK_S):
            self.tick()

    def tick(self) -> None:
        with self._lock:
            if self._engine is not None:
                self._engine.tick()

    # ---------------------------------------------------------------- what perception tells us

    def on_perception(self, kind: str, event: dict) -> None:
        with self._lock:
            engine = self._engine
            if engine is None:
                return
            if kind == "mood":
                engine.on_mood(event["mood"])
            elif kind == "presence":
                engine.on_face_present(bool(event["face"]))
            elif kind == "quality":
                from moodmusic.vision.types import QualityReport

                engine.on_quality(QualityReport(bool(event["ok"]), event.get("issue")))

    # ---------------------------------------------------------------- controls

    def _need(self):
        if self._engine is None:
            raise ValueError("Mood music is off.")
        return self._engine

    def control(self, action: str) -> None:
        with self._lock:
            engine = self._need()
            if action == "skip":
                engine.skip()
            elif action == "previous":
                engine.previous()
            elif action in ("pause", "play", "toggle"):
                playing = bool(engine.is_playing)
                if action == "toggle" or (action == "pause") == playing:
                    engine.toggle_pause()
            elif action == "auto_on":
                engine.set_enabled(True)
            elif action == "auto_off":
                engine.set_enabled(False)
            else:
                raise ValueError(f"Unknown music action: {action}")

    def set_mode(self, mode: str) -> None:
        from moodmusic.config import save_settings
        from moodmusic.mood.intent import Mode

        try:
            chosen = Mode(mode)
        except ValueError:
            raise ValueError("The mode is match or lift.") from None
        with self._lock:
            engine = self._need()
            engine.set_mode(chosen)
            self._settings.mode = chosen.value
            save_settings(self._settings, self.folder / "settings.json")

    def not_how_i_feel(self, state: str) -> None:
        from moodmusic.mood.states import FaceState

        try:
            chosen = FaceState(state)
        except ValueError:
            raise ValueError(f"Unknown state: {state}") from None
        with self._lock:
            self._need().not_how_i_feel(chosen)

    def wrong_vibe(self, group: str) -> None:
        from moodmusic.mood.groups import MoodGroup

        try:
            chosen = MoodGroup(group)
        except ValueError:
            raise ValueError(f"Unknown song group: {group}") from None
        with self._lock:
            self._need().wrong_vibe(chosen)

    def devices(self) -> list[dict]:
        with self._lock:
            engine = self._engine
            if engine is not None:
                return [{"id": d.id, "name": d.name, "type": d.type, "active": d.is_active} for d in engine.available_devices()]
        return self.player.devices()

    def set_device(self, device_id: str) -> None:
        with self._lock:
            if self._engine is not None:
                self._engine.set_device(device_id)
                return
        self.player.transfer(device_id)

    def login(self) -> None:
        """Open Spotify's login in the browser. Runs in the background; status() reports progress."""
        if self._login["state"] == "waiting":
            return
        from moodmusic.config import load_settings

        client_id = load_settings(self.folder / "settings.json").spotify_client_id
        if not client_id:
            self._login = {"state": "failed", "detail": "No Spotify app is set up yet. Set it up once in the Mood Music app."}
            return

        def run():
            from moodmusic.spotify.auth import login_interactive

            for host in SPOTIFY_HOSTS:
                egress.allow(host)
            egress.guard_requests()
            try:
                login_interactive(client_id)
                self._login = {"state": "done", "detail": "Logged in to Spotify."}
                self.player.reset()
                with self._lock:
                    if self._engine is not None:
                        self._engine.set_service(self.service_factory(client_id))
            except Exception as exc:
                self._login = {"state": "failed", "detail": f"Spotify login did not finish: {exc}"}

        self._login = {"state": "waiting", "detail": "Finish logging in to Spotify in your browser."}
        threading.Thread(target=run, name="spotify-login", daemon=True).start()

    # ---------------------------------------------------------------- the plain player

    def choosing(self) -> bool:
        """Whether mood music is running and choosing the songs."""
        with self._lock:
            return self._engine is not None and bool(getattr(self._engine, "_enabled", True))

    def play(self, uri: str) -> None:
        """Play what the owner chose. Mood music, if on, stops choosing so it does not talk over them."""
        self.player.play(uri)
        with self._lock:
            if self._engine is not None:
                self._engine.set_enabled(False)

    def player_control(self, action: str, value: int | None = None) -> None:
        """While mood music chooses, skipping and pausing go through it, so it keeps track; otherwise straight to Spotify."""
        if action in ("next", "previous", "toggle") and self.choosing():
            self.control({"next": "skip"}.get(action, action))
            return
        self.player.control(action, value)

    def player_status(self) -> dict:
        from .player import PlayerError

        status = self.status()
        reply = {"logged_in": status["logged_in"], "login": status["login"], "now": None, "problem": "",
                 "mood": {"enabled": status["enabled"], "running": status["running"], "choosing": self.choosing(),
                          "pick": status["now"], "mode": status["mode"], "message": status["message"], "kind": status["kind"]}}
        if not status["logged_in"]:
            return reply
        try:
            reply["now"] = self.player.now()
        except PlayerError as exc:
            reply["problem"] = str(exc)
        return reply

    # ---------------------------------------------------------------- status

    def status(self) -> dict:
        with self.connect() as connection:
            enabled = self.is_enabled(connection)
        with self._lock:
            engine = self._engine
            logged_in = bool(self.token_present())
            base = {"enabled": enabled, "running": engine is not None, "logged_in": logged_in, "login": dict(self._login),
                    "now": None, "playing": False, "mode": None, "message": "", "kind": "ok", "auto": False, "groups": {}}
            if engine is None:
                base["message"] = "Mood music is off." if not enabled else "Mood music is starting."
                return base
            status = engine.status
            pick = engine.current_pick
            base.update(
                playing=bool(engine.is_playing), mode=self._settings.mode, auto=bool(getattr(engine, "_enabled", True)),
                kind=status.kind, message=status.message,
                groups={group.value: count for group, count in self._library.counts().items()} if self._library else {},
            )
            if not logged_in:
                base.update(kind="warning", message="Log in to Spotify to let me play music.")
            if pick is not None:
                base["now"] = {"title": pick.song.title, "artist": pick.song.artist, "group": pick.group.value,
                               "reason": pick.reason, "uri": pick.song.uri}
            return base
