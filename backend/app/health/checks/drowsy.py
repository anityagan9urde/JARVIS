from ..base import Check as Base, Signal, Sustained

HOLD_S = 180.0
TIRED_MOODS = {"tired", "sleepy"}


class Check(Base):
    name = "drowsy"
    title = "Tiredness"
    about = "Drooping eyelids, yawns or long blinks for three minutes bring a suggestion to rest."
    cooldown_s = 30 * 60

    def __init__(self):
        self.mood_state = ""
        self.tired = Sustained(HOLD_S)
        self.perclos = 0.0

    def mood(self, state: str, now: float) -> None:
        self.mood_state = state

    def body(self, body: dict, now: float) -> list[Signal]:
        if not body.get("face"):
            return []
        self.perclos = float(body.get("perclos") or 0.0)
        signs = (self.perclos >= 0.15 or int(body.get("yawns") or 0) >= 2 or int(body.get("long_closures") or 0) >= 2
                 or self.mood_state in TIRED_MOODS)
        if self.tired.update(signs, now) and self.due(now):
            self.fired(now)
            return [Signal("nudge", "You look tired. A short break, some water or fresh air might help.")]
        return []

    def absent(self, now: float) -> None:
        self.tired.reset()

    def today(self, now: float) -> dict:
        return {"eyelid_closure": round(self.perclos * 100)}
