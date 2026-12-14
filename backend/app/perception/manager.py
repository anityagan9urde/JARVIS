"""Runs the perception process, restarts it if it dies, and keeps the worker's view of it.

The worker sees only events: is there a face, where, whose, in what state.
The camera is off until the owner turns watching on, and that choice is remembered.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from typing import Any, Callable

from .. import vault
from . import child
from .presence import Presence

log = logging.getLogger(__name__)

SETTINGS_KEY = "perception.settings"
OWNER_KEY = "perception.owner"
LAST_SEEN_KEY = "perception.last_owner_seen"
DEFAULTS = {"enabled": False, "camera_index": None, "gestures": False}
PRESENCE_TICK_S = 5.0
SAVE_SEEN_EVERY_S = 60.0


def load_settings(connection, key: str = SETTINGS_KEY) -> dict:
    return {**DEFAULTS, **(vault.get(connection, key, {}) or {})}


class _ThreadRunner:
    """Runs the loop in a thread. Used by tests, and anywhere a process is not wanted."""

    def __init__(self, parts):
        self.parts = parts

    def queues(self):
        return queue.Queue(), queue.Queue()

    def start(self, config, events, commands):
        thread = threading.Thread(target=child.run, args=(config, events, commands, self.parts() if self.parts else None),
                                  name="perception-child", daemon=True)
        thread.start()
        return thread

    def kill(self, handle):
        handle.join(timeout=5)


class _ProcessRunner:
    def __init__(self):
        import multiprocessing

        self.context = multiprocessing.get_context("spawn")

    def queues(self):
        return self.context.Queue(), self.context.Queue()

    def start(self, config, events, commands):
        process = self.context.Process(target=child.child_main, args=(config, events, commands), name="jarvis-perception", daemon=True)
        process.start()
        return process

    def kill(self, handle):
        handle.join(timeout=5)
        if handle.is_alive():
            handle.terminate()
            handle.join(timeout=3)


class Perception:
    def __init__(self, connect, config: Callable[[], dict], greeter: Callable[[float | None], str] | None = None,
                 runner: str = "process", parts=None, clock: Callable[[], float] = time.time,
                 restart_delays: tuple = (2, 5, 15, 30, 60), settings_key: str = SETTINGS_KEY, track_presence: bool = True):
        self.connect = connect
        self.settings_key = settings_key
        self.track_presence = track_presence   # the room camera does not greet or count as the owner arriving
        self.config = config
        self.greeter = greeter
        self.clock = clock
        self.restart_delays = restart_delays
        self.runner = _ThreadRunner(parts) if runner == "thread" else _ProcessRunner()
        self.listeners: list[Callable[[str, dict], None]] = []
        self._lock = threading.RLock()
        self._handle = None
        self._events = self._commands = None
        self._reader: threading.Thread | None = None
        self._stopping = threading.Event()
        self._waiters: dict[str, tuple[threading.Event, dict]] = {}
        self._owner: list = []
        self._presence = Presence()
        self._last_saved_seen = 0.0
        self._saw_stopped = False
        self.gestures_on = False     # the remembered choice, kept here so listeners never read the vault per event
        self._state = self._blank()

    def _blank(self) -> dict:
        return {
            "running": False, "paused": False, "camera": "off", "face": False, "faces": 0, "owner": None,
            "someone_else": False, "look": None, "quality": None, "mood": None, "calibration": None,
            "enrolled": False, "enrolling": False, "greeting": None, "crashes": 0, "last_crash": None, "pid": None,
            "home": "unknown", "measuring": False, "live_pulse": False, "blind": False,
            "gestures_available": None, "armed": False, "last_gesture": None,
        }

    # ---------------------------------------------------------------- settings

    def set_enabled(self, connection, enabled: bool) -> dict:
        settings = {**load_settings(connection, self.settings_key), "enabled": bool(enabled)}
        vault.put(connection, self.settings_key, settings)
        return settings

    def set_gestures(self, connection, on: bool) -> dict:
        """Hand gestures on or off. Remembered; a running webcam process is told, not restarted."""
        settings = {**load_settings(connection, self.settings_key), "gestures": bool(on)}
        vault.put(connection, self.settings_key, settings)
        self.gestures_on = bool(on)
        self._send("gestures", bool(on))
        if not on:
            self._state["armed"] = False
        return settings

    def set_camera(self, connection, index: int | None) -> dict:
        settings = {**load_settings(connection, self.settings_key), "camera_index": index}
        vault.put(connection, self.settings_key, settings)
        return settings

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        with self.connect() as connection:
            settings = load_settings(connection, self.settings_key)
            self._owner = vault.get(connection, OWNER_KEY, []) or []
            last_seen = vault.get(connection, LAST_SEEN_KEY, None)
        self.gestures_on = bool(settings.get("gestures"))
        if not settings["enabled"]:
            return
        with self._lock:
            if self._reader is not None and self._reader.is_alive():
                return
            self._stopping.clear()
            self._presence = Presence(last_owner_seen=last_seen)
            self._state.update(enrolled=bool(self._owner), paused=False)
            self._launch()
            self._reader = threading.Thread(target=self._read, name="perception-reader", daemon=True)
            self._reader.start()

    def _launch(self) -> None:
        config = dict(self.config())
        config["owner"] = self._owner
        with self.connect() as connection:
            settings = load_settings(connection, self.settings_key)
        if settings.get("camera_index") is not None:
            config["camera_index"] = settings["camera_index"]
        config["gestures"] = bool(settings.get("gestures"))
        self._saw_stopped = False
        self._events, self._commands = self.runner.queues()
        self._handle = self.runner.start(config, self._events, self._commands)
        self._state.update(running=True, camera="starting", pid=getattr(self._handle, "pid", None))

    def stop(self) -> None:
        with self._lock:
            self._stopping.set()
            handle, commands, reader = self._handle, self._commands, self._reader
            if commands is not None:
                commands.put(("stop",))
        if handle is not None:
            self.runner.kill(handle)
        if reader is not None:
            reader.join(timeout=5)
        if handle is not None:
            self._drain()
        with self._lock:
            self._handle = None
            self._reader = None
            self._state.update(running=False, camera="off", face=False, faces=0, look=None, pid=None)

    def _drain(self) -> None:
        """Handle what the stopped process said last (a cancel for an open Task View, say), then make sure listeners hear
        that it stopped, even when it was killed before it could say so."""
        events = self._events
        while events is not None:
            try:
                event = events.get_nowait()
            except (queue.Empty, EOFError, OSError, ValueError):
                break
            try:
                self._handle_event(event)
            except Exception:
                log.exception("Handling a perception event failed")
        if not self._saw_stopped:
            self._handle_event({"kind": "stopped"})

    def _send(self, *command) -> bool:
        commands = self._commands
        if commands is None or not self._state["running"]:
            return False
        commands.put(command)
        return True

    def pause(self) -> None:
        if self._send("pause"):
            self._state.update(paused=True, face=False, look=None)

    def resume(self) -> None:
        if self._send("resume"):
            self._state.update(paused=False)

    def recheck(self) -> None:
        self._send("recheck")

    def calibrate(self) -> bool:
        return self._send("calibrate")

    def force_mood(self, state) -> bool:
        return self._send("force", getattr(state, "value", state))

    def set_hold(self, seconds: float) -> bool:
        return self._send("hold", seconds)

    def set_live_pulse(self, on: bool) -> bool:
        """Switch the continuous heart rate on or off. Readings arrive as pulse_live events."""
        self._state["live_pulse"] = bool(on)
        return self._send("live_pulse", bool(on))

    def measure_pulse(self, seconds: float = 30.0) -> bool:
        """Ask for a short burst that reads the pulse from the face. The answer arrives as a vitals event."""
        if not self._send("vitals", float(seconds)):
            return False
        self._state["measuring"] = True
        return True

    def set_fps(self, fps: float) -> bool:
        return self._send("fps", fps)

    # ---------------------------------------------------------------- requests that wait for an answer

    def _ask(self, command: tuple, kind: str, timeout: float) -> dict | None:
        key = kind if kind != "frame" else command[1]
        done = threading.Event()
        holder: dict = {}
        self._waiters[key] = (done, holder)
        try:
            if not self._send(*command):
                return None
            if not done.wait(timeout):
                return None
            return holder
        finally:
            self._waiters.pop(key, None)

    def frame(self, timeout: float = 3.0) -> bytes | None:
        """One JPEG of what the camera sees now. Kept in memory only."""
        answer = self._ask(("frame", uuid.uuid4().hex), "frame", timeout)
        return answer.get("jpeg") if answer else None

    def enroll(self, seconds: float = 8.0) -> dict:
        self._state["enrolling"] = True
        try:
            answer = self._ask(("enroll", seconds), "enrolled", seconds + 15)
        finally:
            self._state["enrolling"] = False
        if answer is None:
            return {"ok": False, "detail": "Watching is off, so I could not see your face."}
        if not answer.get("ok"):
            return {"ok": False, "detail": answer.get("detail", "I could not learn your face.")}
        self._owner = answer["embeddings"]
        with self.connect() as connection:
            vault.put(connection, OWNER_KEY, self._owner)
        self._state["enrolled"] = True
        return {"ok": True, "samples": len(self._owner)}

    def forget_owner(self) -> None:
        self._owner = []
        with self.connect() as connection:
            vault.put(connection, OWNER_KEY, [])
        self._send("owner", [])
        self._state.update(enrolled=False, owner=None)

    def ack_greeting(self, greeting_id: str) -> None:
        greeting = self._state.get("greeting")
        if greeting and greeting["id"] == greeting_id:
            self._state["greeting"] = None

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._state)

    # ---------------------------------------------------------------- the reading thread

    def _read(self) -> None:
        delay_index = 0
        next_tick = 0.0
        while not self._stopping.is_set():
            events = self._events
            try:
                event = events.get(timeout=0.25)
            except queue.Empty:
                event = None
            except (EOFError, OSError):
                event = None
            if event is not None:
                try:
                    self._handle_event(event)
                    if event.get("kind") == "status" and event.get("camera") == "ok":
                        delay_index = 0
                except Exception:
                    log.exception("Handling a perception event failed")
            now = time.monotonic()
            if now >= next_tick:
                next_tick = now + PRESENCE_TICK_S
                self._tick_presence()
            handle = self._handle
            if handle is not None and not handle.is_alive() and not self._stopping.is_set():
                self._state.update(crashes=self._state["crashes"] + 1, last_crash=self.clock(), camera="restarting", face=False)
                log.warning("The perception process stopped unexpectedly; restarting")
                if not self._saw_stopped:
                    # A native crash says nothing: listeners still need to hear it (an open Task View gets closed).
                    self._handle_event({"kind": "stopped", "crashed": True})
                delay = self.restart_delays[min(delay_index, len(self.restart_delays) - 1)]
                delay_index += 1
                if self._stopping.wait(delay):
                    break
                with self._lock:
                    if not self._stopping.is_set():
                        self._launch()

    def _owner_now(self, face: bool, identity: bool | None) -> bool | None:
        if not face:
            return False
        if not self._owner:
            return True  # nobody enrolled: whoever sits here is the owner
        return identity

    def _handle_event(self, event: dict) -> None:
        kind = event.get("kind")
        state = self._state
        if kind == "status":
            state["camera"] = event["camera"]
        elif kind == "presence":
            state.update(face=event["face"], faces=event["faces"])
            if not event["face"]:
                state["look"] = None
                state["owner"] = False if self._owner else None
            self._update_presence(event["face"], None if self._owner else event["face"])
        elif kind == "identity":
            state["owner"] = event["owner"]
            self._update_presence(True, event["owner"])
        elif kind == "look":
            state["look"] = {"x": event["x"], "y": event["y"]}
        elif kind == "sight":
            state["blind"] = bool(event.get("blind"))
        elif kind == "quality":
            state["quality"] = {"ok": event["ok"], "issue": event["issue"], "dim": bool(event.get("dim"))}
        elif kind == "mood":
            state["mood"] = event["view"]
        elif kind == "vitals":
            state["measuring"] = False
        elif kind == "gestures":
            state["gestures_available"] = bool(event["available"])
        elif kind == "hands":
            state["armed"] = bool(event["armed"])
        elif kind == "gesture" and event.get("gesture") not in ("point", "step"):
            state["last_gesture"] = {"kind": event["gesture"], "at": self.clock()}
        elif kind == "calibration":
            state["calibration"] = None if event["progress"] >= 1.0 else event["progress"]
        elif kind in ("frame", "enrolled"):
            key = event.get("id") if kind == "frame" else kind
            waiter = self._waiters.get(key)
            if waiter:
                waiter[1].update(event)
                waiter[0].set()
        elif kind == "stopped":
            self._saw_stopped = True
            state["camera"] = "off" if self._stopping.is_set() else state["camera"]
        for listener in list(self.listeners):
            try:
                listener(kind, event)
            except Exception:
                log.exception("A perception listener failed")

    def _update_presence(self, face: bool, owner: bool | None) -> None:
        if not self.track_presence:
            return
        if owner is None and face:
            return  # wait until we know who it is
        now = self.clock()
        happened = self._presence.update(now, face=face, owner=bool(owner))
        self._state.update(someone_else=self._presence.someone_else, home=self._presence.state)
        if owner and now - self._last_saved_seen >= SAVE_SEEN_EVERY_S:
            self._save_seen(now)
        if happened and happened["kind"] == "arrived":
            self._save_seen(now)
            text = None
            if self.greeter is not None:
                try:
                    text = self.greeter(happened["away_seconds"])
                except Exception:
                    log.exception("Composing the greeting failed")
            if text:
                self._state["greeting"] = {"id": uuid.uuid4().hex, "text": text, "at": now, "away_seconds": happened["away_seconds"]}

    def _tick_presence(self) -> None:
        if self._state["running"] and not self._state["face"] and not self._state["paused"]:
            self._update_presence(False, False)

    def _save_seen(self, now: float) -> None:
        self._last_saved_seen = now
        try:
            with self.connect() as connection:
                vault.put(connection, LAST_SEEN_KEY, now)
        except Exception:
            log.exception("Saving when the owner was last seen failed")
