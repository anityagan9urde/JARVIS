import time

from ..base import Check as Base


class Check(Base):
    name = "rhythm"
    title = "Daily rhythm"
    about = "The first and last time I see you each day. A trend only."

    def __init__(self):
        self.day = ""
        self.first: float | None = None
        self.last: float | None = None

    def body(self, body: dict, now: float):
        if body.get("face"):
            day = time.strftime("%Y-%m-%d", time.localtime(now))
            if day != self.day:
                self.day, self.first = day, now
            self.last = now
        return []

    def today(self, now: float) -> dict:
        clock = lambda at: None if at is None else time.strftime("%H:%M", time.localtime(at))  # noqa: E731
        if self.day != time.strftime("%Y-%m-%d", time.localtime(now)):
            return {"first_seen": None, "last_seen": None}
        return {"first_seen": clock(self.first), "last_seen": clock(self.last)}
