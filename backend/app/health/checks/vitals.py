from ..base import Check as Base, Signal

STILL_S = 10.0


class Check(Base):
    name = "vitals"
    title = "Pulse (experimental)"
    about = ("Every 20 minutes, while you sit still, a 30 second reading of your pulse from tiny colour changes in your face. "
             "A rough trend only, never an alarm. Compare it with a fingertip oximeter or a watch before trusting it.")
    default_on = False
    experimental = True
    cooldown_s = 20 * 60

    def body(self, body: dict, now: float) -> list[Signal]:
        if body.get("face") and float(body.get("still_s") or 0.0) >= STILL_S and self.due(now):
            self.fired(now)
            return [Signal("measure")]
        return []
