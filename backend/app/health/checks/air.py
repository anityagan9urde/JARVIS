from ..base import Check as Base, Signal

UNHEALTHY = 150
VERY_UNHEALTHY = 200


class Check(Base):
    name = "air"
    title = "Air quality"
    about = "When the air outside is unhealthy, a reminder to keep the windows closed. At most once a day."
    cooldown_s = 20 * 3600

    def __init__(self):
        self.aqi: float | None = None

    def air(self, aqi: float | None, now: float) -> list[Signal]:
        self.aqi = aqi
        if aqi is None or aqi < UNHEALTHY or not self.due(now):
            return []
        self.fired(now)
        level = "very unhealthy" if aqi >= VERY_UNHEALTHY else "unhealthy"
        return [Signal("nudge", f"The air outside is {level}, AQI {aqi:.0f}. Keep the windows closed and skip outdoor exercise today.")]

    def today(self, now: float) -> dict:
        return {"aqi": None if self.aqi is None else round(self.aqi)}
