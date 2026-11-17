from ..base import Check as Base, Signal

CLOSED_S = 30.0   # eyes closed this long
STILL_S = 15.0    # and the head this still: reading a phone moves, sleep does not
OPEN_S = 2.0      # eyes open this long ends the alarm


class Check(Base):
    name = "asleep"
    title = "Asleep at the desk"
    about = "When keep me awake is on, the alarm sounds if your eyes stay closed for 30 seconds."

    def __init__(self):
        self.armed = False
        self.sounding = False
        self.open_since: float | None = None

    def body(self, body: dict, now: float) -> list[Signal]:
        closed_s = float(body.get("eyes_closed_s") or 0.0)
        if not self.sounding:
            # A face lost while the eyes were closed is a head on the desk: the timer keeps running.
            still = float(body.get("still_s") or 0.0) >= STILL_S or not body.get("face")
            if self.armed and closed_s >= CLOSED_S and still:
                self.sounding = True
                self.open_since = None
                return [Signal("alarm", "Wake up. Your eyes have been closed for " + str(int(closed_s)) + " seconds.")]
            return []
        if body.get("face") and closed_s == 0.0:
            self.open_since = self.open_since if self.open_since is not None else now
            if now - self.open_since >= OPEN_S:
                self.sounding = False
                self.open_since = None
                return [Signal("alarm_clear", "Eyes open again.")]
        else:
            self.open_since = None
        return []
