from ..base import Check as Base, Signal

SCREEN_S = 20 * 60
LOOK_AWAY_S = 20.0
ON_SCREEN = 0.6   # share of the last 30 seconds spent looking at the screen


class Check(Base):
    name = "eyestrain"
    title = "Eye strain"
    about = "After 20 minutes of looking at the screen, a reminder to look 20 feet away for 20 seconds."
    cooldown_s = 20 * 60

    def __init__(self):
        self.start: float | None = None
        self.last_on: float | None = None
        self.blink_rate = 0.0

    def body(self, body: dict, now: float) -> list[Signal]:
        if float(body.get("away_hold_s") or 0.0) >= LOOK_AWAY_S:
            self.start = None  # a proper look away resets the clock
            return []
        if not body.get("face"):
            if self.last_on is not None and now - self.last_on >= LOOK_AWAY_S:
                self.start = None
            return []
        self.blink_rate = float(body.get("blink_rate") or 0.0)
        if float(body.get("gaze_on") or 0.0) < ON_SCREEN:
            return []
        if self.start is None or (self.last_on is not None and now - self.last_on > LOOK_AWAY_S):
            self.start = now
        self.last_on = now
        if now - self.start >= SCREEN_S and self.due(now):
            self.fired(now)
            self.start = now
            text = "Time for 20-20-20. Look at something 20 feet away for 20 seconds."
            if 0 < self.blink_rate < 8:
                text += " You're blinking less than usual, too."
            return [Signal("nudge", text)]
        return []

    def absent(self, now: float) -> None:
        self.start = None

    def today(self, now: float) -> dict:
        return {"screen_minutes": 0 if self.start is None else int((now - self.start) // 60), "blink_rate": round(self.blink_rate, 1)}
