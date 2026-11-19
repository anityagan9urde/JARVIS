"""The shape every health check shares.

A check listens to perception (body, pose, mood), to the air, and to the owner leaving.
It keeps its own numbers and returns signals. The module decides what reaches the owner:
it applies the on/off switch, cooldowns, the global nudge limit, and presence.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Signal:
    # nudge: a gentle word. alarm / alarm_clear: the loud alarm. fall: start the fall stages.
    # measure: ask the camera for a pulse burst.
    kind: str
    text: str = ""


class Check:
    name = ""
    title = ""
    about = ""            # one plain sentence for the Health page
    default_on = True
    cooldown_s = 0.0
    experimental = False

    def body(self, body: dict, now: float) -> list[Signal]:
        return []

    def pose(self, pose: dict, now: float) -> list[Signal]:
        return []

    def mood(self, state: str, now: float) -> None:
        return None

    def sight(self, blind: bool, now: float) -> None:
        """The camera was covered (blind) or uncovered. What it shows meanwhile is not the owner."""
        return None

    def air(self, aqi: float | None, now: float) -> list[Signal]:
        return []

    def absent(self, now: float) -> None:
        """Nobody is at the desk, or watching stopped. Presence-based timers end here."""
        return None

    def today(self, now: float) -> dict:
        """Numbers for the Health page."""
        return {}

    # Timing. A check marks itself fired when it speaks up; the module may hand a nudge back
    # (nobody there, the global limit) and the check tries again later.
    next_at = 0.0

    def due(self, now: float) -> bool:
        return now >= self.next_at

    def fired(self, now: float) -> None:
        self.next_at = now + self.cooldown_s

    def deferred(self, now: float, after: float) -> None:
        self.next_at = now + after


class Sustained:
    """True once a condition has held for a length of time, allowing short interruptions."""

    def __init__(self, hold_s: float, grace_s: float = 10.0):
        self.hold_s = hold_s
        self.grace_s = grace_s
        self.since: float | None = None
        self.last_true: float | None = None

    def update(self, condition: bool, now: float) -> bool:
        if condition:
            if self.since is None or (self.last_true is not None and now - self.last_true > self.grace_s):
                self.since = now
            self.last_true = now
        elif self.last_true is not None and now - self.last_true > self.grace_s:
            self.since = None
        return self.since is not None and condition and now - self.since >= self.hold_s

    def held(self, now: float) -> float:
        return 0.0 if self.since is None else now - self.since

    def reset(self) -> None:
        self.since = self.last_true = None
