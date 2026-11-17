from ..base import Check as Base, Signal, Sustained

HOLD_S = 600.0
TENSE = 0.35  # brow lowered or lips pressed, averaged over 30 seconds


class Check(Base):
    name = "stress"
    title = "Stress"
    about = "Ten minutes of a tense brow and jaw, or a stressed look, bring a suggestion to breathe."
    cooldown_s = 90 * 60

    def __init__(self):
        self.mood_state = ""
        self.tense = Sustained(HOLD_S, grace_s=20.0)
        self.score = 0.0

    def mood(self, state: str, now: float) -> None:
        self.mood_state = state

    def body(self, body: dict, now: float) -> list[Signal]:
        if not body.get("face"):
            return []
        brow, press = float(body.get("brow") or 0.0), float(body.get("press") or 0.0)
        self.score = max(brow, press)
        if self.tense.update(self.mood_state == "stressed" or self.score >= TENSE, now) and self.due(now):
            self.fired(now)
            return [Signal("nudge", "You look tense. Drop your shoulders and take three slow breaths.")]
        return []

    def absent(self, now: float) -> None:
        self.tense.reset()

    def today(self, now: float) -> dict:
        return {"tense_minutes": int(self.tense.held(now) // 60)}
