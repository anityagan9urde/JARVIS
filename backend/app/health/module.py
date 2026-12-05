"""The health module: routes perception to the checks and decides what reaches the owner.

It applies each check's switch, cooldowns, one nudge per five minutes at most, and presence.
It runs the sleep alarm and the fall stages, records numbers each minute, and keeps
its data in its own tables. Nothing here is medical advice or a medical device.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections import deque
from datetime import date, datetime, timedelta
from statistics import mean, median
from typing import Callable

from .. import vault
from . import live, rppg, store
from .base import Signal
from .checks import default_checks, fall as fall_check

log = logging.getLogger(__name__)

SETTINGS_KEY = "health.settings"
NUDGE_GAP_S = 300.0
PRESENT_TIMEOUT_S = 15.0
QUIET_AFTER_STOP_S = 300.0
FALL_ASK_S = 30.0
MINUTE_S = 60.0
AIR_RECHECK_S = 600.0
PULSE_RANGE = (40.0, 180.0)
CLOSE_AGREEMENT = 0.5
LIVE_KEEP_S = 20.0       # the Health page keeps the live heart rate running while it is open
LIVE_RESEND_S = 15.0     # say it again now and then, in case the camera process restarted
FRESH_S = 5.0
FINE = re.compile(r"\b(ok|okay|fine|yes|yeah|yep|alright|all right|i'?m good|not hurt)\b", re.IGNORECASE)


def _default_settings() -> dict:
    return {"checks": {}, "keep_awake": False, "schedule": None, "posture_baseline": None}


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


class HealthModule:
    def __init__(self, connect, clock: Callable[[], float] = time.time, confirm_fall: Callable[[], bool | None] | None = None,
                 measure_pulse: Callable[[float], None] | None = None, run: Callable[[Callable[[], None]], None] | None = None,
                 checks: list | None = None, live_pulse: Callable[[bool], None] | None = None):
        self.connect = connect
        self.clock = clock
        self.confirm_fall = confirm_fall
        self.measure_pulse = measure_pulse
        self.run = run or (lambda work: threading.Thread(target=work, name="health-fall", daemon=True).start())
        self.checks = {check.name: check for check in (checks or default_checks())}
        self._lock = threading.RLock()
        self._nudges: list[dict] = []
        self.alarm: dict | None = None
        self.fall: dict | None = None
        self.pulse: dict | None = None
        self.pulse_note = ""
        self._quiet_until = 0.0
        self._present = False
        self._last_body: float | None = None
        self._last_face: float | None = None
        self._aqi: float | None = None
        self.live_pulse = live_pulse
        self.heart = live.Heart()
        self.recent = live.Recent()
        self._live_until = 0.0
        self._live_on = False
        self._live_sent = 0.0
        self._last_pose: tuple[float, dict] | None = None
        self._seated: deque = deque(maxlen=600)
        self._mood: dict | None = None
        self._body_event: dict | None = None
        self._body_state = ("away", clock())
        self.room_fall = fall_check.Check()   # the same fall check, on the room camera's view
        self._desk_blind = False
        self._room_blind = False
        self._room_face = False
        self._air_checked = 0.0
        self._minute = self._new_minute(clock())
        self._settings = _default_settings()
        self._last_nudge = 0.0
        self._loaded = False

    def _load(self) -> None:
        """Read settings and past nudges on first use: the worker builds its tables after this object exists."""
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            with self.connect() as connection:
                store.setup(connection)
                self._settings = {**_default_settings(), **(vault.get(connection, SETTINGS_KEY) or {})}
                last = store.last_nudges(connection)
            for name, at in last.items():
                if name in self.checks:
                    self.checks[name].next_at = at + self.checks[name].cooldown_s
            self._last_nudge = max(last.values(), default=0.0)
            self._loaded = True
            self._apply_settings()

    # ------------------------------------------------------------ settings

    def settings(self) -> dict:
        self._load()
        with self._lock:
            return {**self._settings, "checks": dict(self._settings["checks"])}

    def save_settings(self, connection, changes: dict) -> dict:
        self._load()
        with self._lock:
            merged = {**self._settings}
            if "checks" in changes:
                merged["checks"] = {**self._settings["checks"], **{key: bool(value) for key, value in changes["checks"].items() if key in self.checks}}
            for key in ("keep_awake", "schedule", "posture_baseline"):
                if key in changes:
                    merged[key] = changes[key]
            if merged["schedule"]:
                _minutes(merged["schedule"]["start"]), _minutes(merged["schedule"]["end"])  # raises on a bad time
            self._settings = merged
            vault.put(connection, SETTINGS_KEY, merged)
            self._apply_settings()
            return self.settings()

    def _apply_settings(self) -> None:
        posture = self.checks.get("posture")
        if posture is not None:
            posture.baseline = self._settings.get("posture_baseline")
        self._arm(self.clock())

    def on(self, name: str) -> bool:
        self._load()
        check = self.checks[name]
        return bool(self._settings["checks"].get(name, check.default_on))

    def armed(self, now: float | None = None) -> bool:
        self._load()
        if self._settings.get("keep_awake"):
            return True
        schedule = self._settings.get("schedule")
        if not schedule:
            return False
        local = time.localtime(self.clock() if now is None else now)
        minute = local.tm_hour * 60 + local.tm_min
        start, end = _minutes(schedule["start"]), _minutes(schedule["end"])
        return start <= minute < end if start <= end else (minute >= start or minute < end)

    def _arm(self, now: float) -> None:
        asleep = self.checks.get("asleep")
        if asleep is None:
            return
        asleep.armed = self.armed(now) and self.on("asleep")
        if not asleep.armed and self.alarm and self.alarm["reason"] == "asleep":
            self._end_alarm(now, "Keep me awake was switched off.")

    # ------------------------------------------------------------ input

    def on_perception(self, kind: str, event: dict) -> None:
        self._load()
        now = self.clock()
        with self._lock:
            if kind == "body":
                self._last_body = now
                self._live_body(event, now)
                if event.get("face"):
                    self._last_face = now
                    self._present = True
                    if self.fall and self.fall["stage"] in ("confirming", "asking"):
                        self._resolve_fall(now, "You came back into view.")
                    self._sample(event)
                for check in self._enabled():
                    for signal in check.body(event, now):
                        self._signal(check.name, signal, now)
            elif kind == "pose":
                self._last_pose = (now, event)
                centre = live._centre(event.get("points") or {}) if event.get("visible") else None
                if centre is not None and self._last_face is not None and now - self._last_face <= 2.0:
                    self._seated.append(centre)
                for check in self._enabled():
                    for signal in check.pose(event, now):
                        self._signal(check.name, signal, now)
                posture = self.checks.get("posture")
                if posture is not None and posture.share is not None and event.get("visible"):
                    self._minute["posture"].append(posture.share)
            elif kind == "sight":
                self._desk_blind = bool(event.get("blind"))
                for check in self.checks.values():
                    check.sight(self._desk_blind, now)
                with self.connect() as connection:
                    store.event(connection, "fall", "observation",
                                "The desk camera was covered." if self._desk_blind else "The desk camera can see again.", now)
            elif kind == "mood":
                state = (event.get("view") or {}).get("state")
                if state:
                    if not self._mood or self._mood.get("state") != state:
                        self._mood = {**event["view"], "since": now}
                    else:
                        self._mood = {**event["view"], "since": self._mood["since"]}
                    for check in self._enabled():
                        check.mood(state, now)
            elif kind == "vitals":
                self._pulse(event, now)
            elif kind == "pulse_live":
                bpm = event.get("bpm")
                if self.heart.add(now, bpm, float(event.get("quality") or 0.0)):
                    self.recent.add("heart", now, float(bpm))
                    self._minute["pulse"].append(float(bpm))
            elif kind in ("stopped",) or (kind == "status" and event.get("camera") in ("off", "paused", "unavailable")):
                self._absent(now)

    def on_room(self, kind: str, event: dict) -> None:
        """Events from the room camera. It watches for falls across the whole room."""
        self._load()
        now = self.clock()
        with self._lock:
            if kind == "presence":
                self._room_face = bool(event.get("face"))
            elif kind == "sight":
                self._room_blind = bool(event.get("blind"))
                self.room_fall.sight(self._room_blind, now)
            elif kind == "pose" and self.on("fall"):
                self.room_fall.body({"face": self._room_face}, now)
                for signal in self.room_fall.pose(event, now):
                    self._signal("fall", signal, now, source="room")

    def on_air(self, aqi: float | None) -> None:
        self._load()
        now = self.clock()
        with self._lock:
            self._aqi = aqi
            self._air_checked = now
            if "air" in self.checks and self.on("air"):
                for signal in self.checks["air"].air(aqi, now):
                    self._signal("air", signal, now)

    def tick(self) -> None:
        """Called every few seconds: presence timeout, schedule, fall timeout, minute records, air."""
        self._load()
        now = self.clock()
        with self._lock:
            if self._present and (self._last_face is None or now - self._last_face > PRESENT_TIMEOUT_S):
                self._absent(now)
            self._arm(now)
            self._steer_live(now)
            if self.fall and self.fall["stage"] == "asking" and now >= self.fall["until"]:
                self.fall = {**self.fall, "stage": "alarm"}
                self._raise_alarm("fall", "No answer after a possible fall.", now)
            if now - self._minute["start"] >= MINUTE_S:
                self._flush_minute(now)
            if self._aqi is not None and now - self._air_checked >= AIR_RECHECK_S:
                self.on_air(self._aqi)

    def _enabled(self):
        return [check for check in self.checks.values() if self.on(check.name)]

    def _absent(self, now: float) -> None:
        if not self._present:
            return
        self._present = False
        for check in self.checks.values():
            check.absent(now)

    # ------------------------------------------------------------ signals

    def _signal(self, name: str, signal: Signal, now: float, source: str = "desk") -> None:
        self._load()
        check = self.checks[name]
        if signal.kind == "nudge":
            if not self._present:
                check.deferred(now, 0.0)
            elif self.alarm or self.fall:
                check.deferred(now, 60.0)
            elif now - self._last_nudge < NUDGE_GAP_S:
                check.deferred(now, max(30.0, NUDGE_GAP_S - (now - self._last_nudge)))
            else:
                self._last_nudge = now
                with self.connect() as connection:
                    nudge_id = store.event(connection, name, "nudge", signal.text, now)
                self._nudges.append({"id": nudge_id, "check": name, "text": signal.text, "at": now})
        elif signal.kind == "alarm":
            if now >= self._quiet_until:
                self._raise_alarm(name, signal.text, now)
        elif signal.kind == "alarm_clear":
            if self.alarm and self.alarm["reason"] == name:
                self._end_alarm(now, signal.text)
        elif signal.kind == "fall":
            if self.fall is None:
                self.fall = {"id": uuid.uuid4().hex, "stage": "confirming", "since": now, "detail": signal.text, "source": source, "trail": []}
                with self.connect() as connection:
                    store.event(connection, "fall", "alert", "Possible fall: " + signal.text, now)
                self.run(self._confirm)
        elif signal.kind == "measure" and self.measure_pulse is not None:
            self.measure_pulse(30.0)

    def _raise_alarm(self, reason: str, text: str, now: float) -> None:
        if self.alarm is not None:
            return
        self.alarm = {"id": uuid.uuid4().hex, "reason": reason, "text": text, "since": now}
        with self.connect() as connection:
            store.event(connection, reason, "alarm", text, now)

    def _end_alarm(self, now: float, text: str) -> None:
        if self.alarm is None:
            return
        reason = self.alarm["reason"]
        self.alarm = None
        with self.connect() as connection:
            store.event(connection, reason, "alarm_end", text, now)

    def stop_alarm(self) -> None:
        self._load()
        now = self.clock()
        with self._lock:
            if self.alarm is None and self.fall is None:
                return
            self._quiet_until = now + QUIET_AFTER_STOP_S
            if self.fall is not None:
                self._resolve_fall(now, "The alarm was stopped by hand.")
            self._end_alarm(now, "Stopped by hand.")

    def ack(self, nudge_id: str) -> None:
        self._load()
        with self._lock:
            self._nudges = [nudge for nudge in self._nudges if nudge["id"] != nudge_id]

    # ------------------------------------------------------------ the fall stages

    def _confirm(self) -> None:
        """Look into a possible fall (see investigate.py) and act on what was found."""
        verdict, trail = None, []
        if self.confirm_fall is not None:
            try:
                found = self.confirm_fall(self.fall.get("source", "desk") if self.fall else "desk")
            except Exception:
                log.exception("Checking a possible fall failed")
                found = None
            verdict, trail = (found.verdict, list(found.trail)) if hasattr(found, "verdict") else (found, [])
        now = self.clock()
        with self._lock:
            if self.fall is None or self.fall["stage"] != "confirming":
                return
            with self.connect() as connection:
                for step in trail:
                    store.event(connection, "fall", "observation", step, now)
            if verdict is False:
                self.fall = None
                if not trail:
                    with self.connect() as connection:
                        store.event(connection, "fall", "observation", "A second look found no fall.", now)
                return
            self.fall = {**self.fall, "stage": "asking", "until": now + FALL_ASK_S, "question": "Are you all right?",
                         "ask_id": uuid.uuid4().hex, "trail": trail, "seen": verdict is True}

    def reply(self, text: str) -> bool:
        """The owner said or typed something while the fall question is open. True if it answers it."""
        self._load()
        with self._lock:
            if not self.fall or self.fall["stage"] not in ("confirming", "asking", "alarm") or not FINE.search(text or ""):
                return False
            self._resolve_fall(self.clock(), "You said you are fine.")
            return True

    def fall_ok(self) -> None:
        self._load()
        with self._lock:
            if self.fall:
                self._resolve_fall(self.clock(), "You said you are fine.")

    def _resolve_fall(self, now: float, text: str) -> None:
        self.fall = None
        with self.connect() as connection:
            store.event(connection, "fall", "observation", text, now)
        if self.alarm and self.alarm["reason"] == "fall":
            self._end_alarm(now, text)

    # ------------------------------------------------------------ posture and pulse

    def learn_posture(self) -> bool:
        self._load()
        posture = self.checks.get("posture")
        now = self.clock()
        with self._lock:
            if posture is None or not posture.learn(now):
                return False
            with self.connect() as connection:
                self.save_settings(connection, {"posture_baseline": posture.baseline})
            return True

    def measure_now(self) -> bool:
        if self.measure_pulse is None:
            return False
        self.measure_pulse(30.0)
        return True

    def _pulse(self, event: dict, now: float) -> None:
        bpm, quality = event.get("bpm"), float(event.get("quality") or 0.0)
        # A close reading's quality is the share of its windows that agree: keep it when most of them do.
        if bpm is None or quality < CLOSE_AGREEMENT or not PULSE_RANGE[0] <= float(bpm) <= PULSE_RANGE[1]:
            self.pulse_note = event.get("detail") or "That reading was too noisy to keep. Sit still in good light and try again."
            return
        self.pulse = {"bpm": round(float(bpm), 1), "quality": round(quality, 2), "at": now}
        self.pulse_note = ""
        with self.connect() as connection:
            store.reading(connection, "pulse", float(bpm), now)

    # ------------------------------------------------------------ minute records and trends

    @staticmethod
    def _new_minute(now: float) -> dict:
        return {"start": now, "face": 0, "blink": [], "perclos": [], "tension": [], "posture": [], "pulse": []}

    def _sample(self, body: dict) -> None:
        minute = self._minute
        minute["face"] += 1
        minute["blink"].append(float(body.get("blink_rate") or 0.0))
        minute["perclos"].append(float(body.get("perclos") or 0.0))
        minute["tension"].append(max(float(body.get("brow") or 0.0), float(body.get("press") or 0.0)))

    def _flush_minute(self, now: float) -> None:
        minute, self._minute = self._minute, self._new_minute(now)
        if not minute["face"]:
            return
        at = minute["start"]
        with self.connect() as connection:
            store.reading(connection, "present", 1.0, at)
            for metric in ("blink", "perclos", "tension", "posture"):
                if minute[metric]:
                    store.reading(connection, metric, mean(minute[metric]), at)
            if len(minute["pulse"]) >= 3:
                store.reading(connection, "pulse", float(median(minute["pulse"])), at)

    def trends(self, days: int = 14) -> list[dict]:
        self._load()
        today = date.fromtimestamp(self.clock())
        first_day = today - timedelta(days=days - 1)
        since = datetime.combine(first_day, datetime.min.time()).timestamp()
        with self.connect() as connection:
            readings = store.readings_since(connection, since)
            events = store.events_since(connection, since)
        out = []
        for offset in range(days):
            day = first_day + timedelta(days=offset)
            label = day.isoformat()
            mine = [(metric, value, at) for metric, value, at in readings if date.fromtimestamp(at) == day]
            present = sorted(at for metric, _, at in mine if metric == "present")
            values = lambda name: [value for metric, value, _ in mine if metric == name]  # noqa: E731
            pulse, blink = values("pulse"), values("blink")
            out.append({
                "day": label,
                "sitting_minutes": len(present),
                "first_seen": time.strftime("%H:%M", time.localtime(present[0])) if present else None,
                "last_seen": time.strftime("%H:%M", time.localtime(present[-1] + MINUTE_S)) if present else None,
                "nudges": sum(1 for item in events if item["kind"] == "nudge" and date.fromtimestamp(item["at"]) == day),
                "alarms": sum(1 for item in events if item["kind"] == "alarm" and date.fromtimestamp(item["at"]) == day),
                "pulse": round(mean(pulse)) if pulse else None,
                "blink_rate": round(mean(blink), 1) if blink else None,
            })
        return out

    # ------------------------------------------------------------ live: right now and recent averages

    def keep_live(self) -> None:
        """The Health page is open: keep the continuous heart rate running for a little while longer."""
        self._load()
        now = self.clock()
        with self._lock:
            self._live_until = now + LIVE_KEEP_S
            self._steer_live(now)

    def _steer_live(self, now: float) -> None:
        wanted = self.on("vitals") or now < self._live_until
        if self.live_pulse is None:
            return
        if wanted != self._live_on or (wanted and now - self._live_sent >= LIVE_RESEND_S):
            self._live_on = wanted
            self._live_sent = now
            try:
                self.live_pulse(wanted)
            except Exception:
                log.exception("Switching the live heart rate failed")

    def _live_body(self, event: dict, now: float) -> None:
        self._body_event = event
        face = bool(event.get("face"))
        pose = self._last_pose[1] if self._last_pose and now - self._last_pose[0] <= 2.0 else None
        seated = float(median(self._seated)) if len(self._seated) >= 20 else None
        state = live.body_state(face, pose, seated)
        if state != self._body_state[0]:
            self._body_state = (state, now)
        self.recent.add("body", now, state)
        if not face:
            return
        if event.get("readable", True):
            self.recent.add("blink", now, float(event.get("blink_rate") or 0.0))
            self.recent.add("attention", now, float(event.get("gaze_on") or 0.0))
            self.recent.add("tension", now, max(float(event.get("brow") or 0.0), float(event.get("press") or 0.0)))
        if self._mood:
            self.recent.add("mood", now, self._mood.get("label") or self._mood.get("state"))
        posture = self.checks.get("posture")
        if posture is not None and posture.share is not None:
            self.recent.add("posture", now, posture.share)

    def live_view(self) -> dict:
        self._load()
        now = self.clock()
        with self._lock:
            body = self._body_event
            fresh = body is not None and self._last_body is not None and now - self._last_body <= FRESH_S
            face = bool(fresh and body.get("face"))
            readable = bool(face and body.get("readable", True))
            bpm = self.heart.bpm(now)
            posture = self.checks.get("posture")
            share = posture.share if posture is not None and posture.baseline is not None else None
            tilt_word = None
            if share is not None:
                tilt_word = "upright" if share >= 0.92 else "slouching" if share < 0.85 else "a little low"
            return {
                "fresh": fresh,
                "heart": {
                    "bpm": bpm, "quality": self.heart.quality(now), "live": self._live_on, "settling": self._live_on and bpm is None and face,
                    "history": [[round(at - now, 1), value] for at, value in self.heart.history(now)],
                },
                "mood": None if not (self._mood and face) else {
                    "state": self._mood.get("state"), "label": self._mood.get("label"), "reason": self._mood.get("reason", ""),
                    "since_s": round(now - self._mood["since"]),
                },
                "body": {"state": self._body_state[0] if fresh else "away", "since_s": round(now - self._body_state[1])},
                "posture": None if share is None or not face else {"upright": round(min(share, 1.2) * 100), "word": tilt_word},
                "eyes": None if not readable else {
                    "blink_rate": float(body.get("blink_rate") or 0.0), "closed_s": float(body.get("eyes_closed_s") or 0.0),
                    "perclos": round(100 * float(body.get("perclos") or 0.0)),
                },
                "attention": round(100 * float(body.get("gaze_on") or 0.0)) if readable else None,
                "tension": live.tension_word(max(float(body.get("brow") or 0.0), float(body.get("press") or 0.0))) if readable else None,
                "readable": readable,
            }

    def averages(self, minutes: float = 10.0) -> dict:
        """Averages over the last few minutes, for JARVIS to answer health questions with."""
        self._load()
        now = self.clock()
        seconds = minutes * 60.0
        with self._lock:
            heart = self.recent.mean("heart", now, seconds)
            blink = self.recent.mean("blink", now, seconds)
            attention = self.recent.mean("attention", now, seconds)
            tension = self.recent.mean("tension", now, seconds)
            posture = self.recent.mean("posture", now, seconds)
            return {
                "minutes": int(minutes),
                "heart_rate": None if heart is None else int(round(heart)),
                "blink_rate": None if blink is None else round(blink, 1),
                "attention": None if attention is None else round(100 * attention),
                "tension": live.tension_word(tension),
                "posture_upright": None if posture is None else round(min(posture, 1.2) * 100),
                "moods": self.recent.shares("mood", now, seconds),
                "body": self.recent.shares("body", now, seconds),
            }

    # ------------------------------------------------------------ views and data

    def snapshot(self) -> dict:
        self._load()
        now = self.clock()
        with self._lock:
            return {
                "present": self._present,
                "armed": self.armed(now),
                "keep_awake": bool(self._settings.get("keep_awake")),
                "schedule": self._settings.get("schedule"),
                "alarm": dict(self.alarm) if self.alarm else None,
                "fall": dict(self.fall) if self.fall else None,
                "cameras": {"desk_covered": self._desk_blind, "room_covered": self._room_blind},
                "nudges": [dict(nudge) for nudge in self._nudges],
                "pulse": dict(self.pulse) if self.pulse else None,
                "pulse_note": self.pulse_note,
                "checks": [{
                    "name": check.name, "title": check.title, "about": check.about, "on": self.on(check.name),
                    "experimental": check.experimental, "today": check.today(now),
                } for check in self.checks.values()],
            }

    def recent_events(self, hours: float = 24.0) -> list[dict]:
        self._load()
        with self.connect() as connection:
            return store.events_since(connection, self.clock() - hours * 3600)

    def export(self) -> dict:
        self._load()
        with self.connect() as connection:
            return {
                "exported_at": self.clock(),
                "settings": self.settings(),
                "readings": [{"metric": metric, "value": value, "at": at} for metric, value, at in store.readings_since(connection, 0)],
                "events": store.events_since(connection, 0),
            }

    def wipe(self) -> None:
        self._load()
        with self._lock:
            with self.connect() as connection:
                store.wipe(connection)
            self._nudges.clear()
            self.pulse = None
            self._minute = self._new_minute(self.clock())
