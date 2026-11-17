from ..base import Check as Base, Signal

NUDGE_AFTER_S = 50 * 60
BREAK_S = 180.0   # away this long counts as a real break


class Check(Base):
    name = "sitting"
    title = "Sitting time"
    about = "After 50 minutes at the desk without a break of three minutes, a reminder to stand up."
    cooldown_s = 25 * 60

    def __init__(self):
        self.start: float | None = None
        self.last_seen: float | None = None

    def body(self, body: dict, now: float) -> list[Signal]:
        if not body.get("face"):
            return []
        if self.last_seen is not None and now - self.last_seen > BREAK_S:
            self.start = None
        if self.start is None:
            self.start = now
        self.last_seen = now
        if now - self.start >= NUDGE_AFTER_S and self.due(now):
            self.fired(now)
            minutes = int((now - self.start) // 60)
            return [Signal("nudge", f"You've been sitting for {minutes} minutes. Stand up and stretch for a minute or two.")]
        return []

    def sitting_s(self, now: float) -> float:
        if self.start is None or self.last_seen is None or now - self.last_seen > BREAK_S:
            return 0.0
        return now - self.start

    def today(self, now: float) -> dict:
        return {"sitting_minutes": int(self.sitting_s(now) // 60)}
