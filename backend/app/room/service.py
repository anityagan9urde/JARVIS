"""The room camera as a whole: its settings, its head (moves, views, gestures), its free will, and its notes.

The Camera Account password is sealed in the vault and never leaves this object except inside the
stream address handed to the camera process, which redacts it in anything it logs.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Callable

from .. import vault
from . import gestures, onvif, tapo
from .will import Will

log = logging.getLogger(__name__)

SETTINGS_KEY = "room.settings"
NOTES_KEY = "room.notes"
VIEW_NAME_MAX = 24
# "locked" fixes the camera in place: nothing JARVIS does may turn it. It is on by default, because the
# camera now set up watches the front door, and it cannot be changed through the API.
DEFAULTS = {"host": None, "username": "", "password": "", "quality": "low", "personality": True,
            "quiet": {"start": "23:00", "end": "08:00"}, "views": {}, "locked": True}
LOCKED_MESSAGE = "This camera is locked in place, so JARVIS will not move it."
WILL_EVERY_S = 5.0


class RoomError(Exception):
    """A request the room camera cannot carry out, with a reason fit to show the owner."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


def in_quiet_hours(quiet: dict | None, now: float) -> bool:
    if not quiet:
        return False
    local = time.localtime(now)
    minute = local.tm_hour * 60 + local.tm_min
    start, end = _minutes(quiet["start"]), _minutes(quiet["end"])
    return start <= minute < end if start <= end else (minute >= start or minute < end)


class RoomService:
    def __init__(self, connect, perception, camera_factory=onvif.Camera, clock: Callable[[], float] = time.time,
                 describe: Callable[[bytes], str | None] | None = None, safety: Callable[[], bool] | None = None,
                 owner_at_desk: Callable[[], bool] | None = None):
        self.connect = connect
        self.perception = perception
        self.camera_factory = camera_factory
        self.clock = clock
        self.describe = describe
        self.safety = safety or (lambda: False)
        self.owner_at_desk = owner_at_desk or (lambda: False)
        self.will = Will()
        self._lock = threading.RLock()
        self._camera = None
        self._player: gestures.Player | None = None
        self._settings: dict | None = None
        self._motion: tuple[float, float | None, float] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_action = ""

    # ------------------------------------------------------------ settings

    def _load(self) -> dict:
        if self._settings is None:
            with self.connect() as connection:
                self._settings = {**DEFAULTS, **(vault.get(connection, SETTINGS_KEY, {}) or {})}
        return self._settings

    def configured(self) -> bool:
        settings = self._load()
        return bool(settings["host"] and settings["username"] and settings["password"])

    def settings_view(self) -> dict:
        settings = self._load()
        view = {key: value for key, value in settings.items() if key not in ("password", "views")}
        view.update(configured=self.configured(), has_password=bool(settings["password"]),
                    password_warning=tapo.password_warning(settings["password"]) if settings["password"] else None,
                    views=sorted(settings["views"]))
        return view

    def save(self, changes: dict) -> dict:
        with self._lock:
            settings = dict(self._load())
            if "host" in changes and changes["host"] is not None:
                try:
                    settings["host"] = tapo.check_host(changes["host"])
                except ValueError as exc:
                    raise RoomError(str(exc), 422) from exc
            for key in ("username", "password", "quality", "personality", "quiet"):
                if key in changes and changes[key] is not None:
                    settings[key] = changes[key]
            if settings["quiet"]:
                _minutes(settings["quiet"]["start"]), _minutes(settings["quiet"]["end"])
            with self.connect() as connection:
                vault.put(connection, SETTINGS_KEY, settings)
            self._settings = settings
            if {"host", "username", "password"} & set(changes):
                self._camera = self._player = None
            return self.settings_view()

    def reset_for_tests(self, locked: bool = True) -> None:
        with self._lock:
            with self.connect() as connection:
                vault.put(connection, SETTINGS_KEY, {**DEFAULTS, "locked": locked})
                vault.put(connection, NOTES_KEY, [])
            self._settings = None
            self._camera = self._player = None

    def stream_url(self) -> str | None:
        settings = self._load()
        if not self.configured():
            return None
        return tapo.stream_url(settings["host"], settings["username"], settings["password"], settings["quality"])

    # ------------------------------------------------------------ the head

    def locked(self) -> bool:
        return bool(self._load()["locked"])

    def _refuse_if_locked(self) -> None:
        if self.locked():
            raise RoomError(LOCKED_MESSAGE, 423)

    def camera(self):
        with self._lock:
            if not self.configured():
                raise RoomError("The room camera is not set up yet. Add it in the Room view.")
            if self._camera is None:
                settings = self._load()
                self._camera = self.camera_factory(settings["host"], settings["username"], settings["password"],
                                                   locked=bool(settings["locked"]))
                self._player = gestures.Player(self._camera)
            return self._camera

    def player(self) -> gestures.Player:
        self.camera()
        return self._player

    def test(self) -> dict:
        try:
            camera = self.camera()
            camera.profile()
        except RoomError as exc:
            return {"ok": False, "detail": str(exc)}
        except onvif.CameraError as exc:
            return {"ok": False, "detail": str(exc)}
        position = getattr(camera, "position", lambda: None)()
        if self.locked():
            return {"ok": True, "detail": "Connected. The camera is locked in place, so JARVIS only watches through it.", "views_supported": False}
        return {"ok": True, "detail": "Connected. The head can turn." + ("" if position is not None else " It does not report where it points, so saved views will not work."),
                "views_supported": position is not None}

    def move(self, pan: float, tilt: float, seconds: float) -> None:
        self._refuse_if_locked()
        try:
            if not self.player().move(pan, tilt, seconds):
                raise RoomError("Resting the motors for a moment. Try again in a few seconds.", 429)
        except onvif.CameraError as exc:
            raise RoomError(str(exc), 502) from exc

    def gesture(self, feeling: str) -> bool:
        if feeling not in gestures.LIBRARY:
            raise RoomError("No gesture for " + repr(feeling) + ".", 422)
        self._refuse_if_locked()
        try:
            return self.player().play(feeling)
        except onvif.CameraError as exc:
            raise RoomError(str(exc), 502) from exc

    def save_view(self, name: str) -> None:
        name = name.strip().lower()
        if not name or len(name) > VIEW_NAME_MAX or not name.replace(" ", "").isalnum():
            raise RoomError("A view name is one or two short words, such as desk or window.", 422)
        position = self.camera().position()
        if position is None:
            raise RoomError("The camera does not report where it points, so it cannot remember views.")
        with self._lock:
            settings = dict(self._load())
            settings["views"] = {**settings["views"], name: [round(position[0], 4), round(position[1], 4)]}
            with self.connect() as connection:
                vault.put(connection, SETTINGS_KEY, settings)
            self._settings = settings

    def go_view(self, name: str) -> None:
        views = self._load()["views"]
        if name not in views:
            raise RoomError("There is no view called " + repr(name) + ". Saved: " + (", ".join(sorted(views)) or "none") + ".", 404)
        self._refuse_if_locked()
        try:
            self.camera().go_to(tuple(views[name]))
        except onvif.CameraError as exc:
            raise RoomError(str(exc), 502) from exc
        self.will.at = name

    def delete_view(self, name: str) -> None:
        with self._lock:
            settings = dict(self._load())
            settings["views"] = {key: value for key, value in settings["views"].items() if key != name}
            with self.connect() as connection:
                vault.put(connection, SETTINGS_KEY, settings)
            self._settings = settings

    # ------------------------------------------------------------ perception and free will

    def on_event(self, kind: str, event: dict) -> None:
        if kind == "motion":
            self._motion = (float(event.get("level") or 0.0), event.get("x"), self.clock())

    def notes(self) -> list[dict]:
        with self.connect() as connection:
            return list(vault.get(connection, NOTES_KEY, []) or [])

    def _note(self, view: str) -> None:
        if self.describe is None:
            return
        frame = self.perception.frame(timeout=3.0)
        if not frame:
            return
        text = self.describe(frame)
        if not text:
            return
        with self.connect() as connection:
            notes = (vault.get(connection, NOTES_KEY, []) or [])[-49:]
            notes.append({"at": datetime.now().isoformat(timespec="minutes"), "view": view, "text": text.strip()[:200]})
            vault.put(connection, NOTES_KEY, notes)

    def context(self) -> dict:
        settings = self._load()
        now = self.clock()
        motion = self._motion if self._motion and now - self._motion[2] <= WILL_EVERY_S * 1.5 else None
        return {
            "enabled": bool(settings["personality"]) and not settings["locked"] and self.configured() and self.perception.snapshot()["running"],
            "quiet": in_quiet_hours(settings["quiet"], now),
            "safety": bool(self.safety()),
            "owner_at_desk": bool(self.owner_at_desk()),
            "motion": (motion[0], motion[1]) if motion else None,
            "views": set(settings["views"]),
        }

    def step(self) -> tuple | None:
        """One turn of the free will: decide, then act. Failures are logged, never raised."""
        action = self.will.tick(self.clock(), self.context())
        if not action:
            return None
        try:
            if action[0] == "go":
                self.go_view(action[1])
            elif action[0] == "turn":
                self.player().move(0.4 if action[1] > 0 else -0.4, 0.0, min(1.5, abs(action[1]) * 3))
            elif action[0] == "scan":
                for pan, seconds in ((-0.35, 1.2), (0.35, 2.4), (-0.35, 1.2)):
                    self.player().move(pan, 0.0, seconds)
            elif action[0] == "note":
                self._note(action[1])
            self.last_action = " ".join(str(part) for part in action)
        except (RoomError, onvif.CameraError) as exc:
            log.info("The room camera could not %s: %s", action, exc)
        return action

    def _run(self) -> None:
        while not self._stop.wait(WILL_EVERY_S):
            try:
                self.step()
            except Exception:
                log.exception("The room camera's free will failed")

    def start(self) -> None:
        if not self.configured():
            return
        self.perception.start()
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="room-will", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.perception.stop()

    def status(self) -> dict:
        snapshot = self.perception.snapshot()
        view = self.settings_view()
        player = self._player
        view.update(
            watching={"running": snapshot["running"], "paused": snapshot["paused"], "camera": snapshot["camera"], "face": snapshot["face"]},
            quiet_now=in_quiet_hours(self._load()["quiet"], self.clock()),
            looking_at=self.will.at, last_action=self.last_action,
            moves_left=max(0, gestures.MAX_MOVES_PER_MINUTE - len(player.history)) if player else gestures.MAX_MOVES_PER_MINUTE,
            notes=self.notes()[-10:],
        )
        return view
