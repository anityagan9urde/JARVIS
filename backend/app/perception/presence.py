"""Home or away, from sightings of the owner at the desk."""
from __future__ import annotations

AWAY_AFTER_S = 10 * 60
GREET_AFTER_S = 30 * 60


class Presence:
    """Feed it each sighting; it says when the owner left and when they came back.

    `last_owner_seen` survives restarts, so coming home after the PC slept still counts.
    """

    def __init__(self, last_owner_seen: float | None = None, away_after_s: float = AWAY_AFTER_S, greet_after_s: float = GREET_AFTER_S):
        self.last_owner_seen = last_owner_seen
        self.last_face_seen = last_owner_seen
        self.away_after_s = away_after_s
        self.greet_after_s = greet_after_s
        self.state = "unknown"
        self.someone_else = False

    def update(self, now: float, face: bool, owner: bool) -> dict | None:
        if face:
            self.last_face_seen = now
        self.someone_else = face and not owner
        if face and owner:
            previous = self.last_owner_seen
            self.last_owner_seen = now
            self.state = "home"
            if previous is None:
                return {"kind": "arrived", "away_seconds": None}
            gone = now - previous
            # This also covers being marked home and then unseen for a long time, as when the PC slept.
            if gone >= self.greet_after_s:
                return {"kind": "arrived", "away_seconds": round(gone)}
            return None
        if self.state == "home" and self.last_owner_seen is not None and now - self.last_owner_seen >= self.away_after_s:
            self.state = "away"
            return {"kind": "left"}
        if self.state == "unknown" and self.last_owner_seen is not None and now - self.last_owner_seen >= self.away_after_s:
            self.state = "away"
        return None
