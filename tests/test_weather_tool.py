import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import support
from agent_support import Script, reply
from app import vault


def cached(at):
    return {
        "at": at.isoformat(), "air_at": at.isoformat(), "place": "Mulund, Mumbai", "air_is_old": False, "weather_is_old": False, "sources": {}, "alerts": [],
        "air": {"pm25": 75.9, "india_aqi": 152, "us_aqi": 165, "band": "moderate", "agreement": "single", "spread": [75.9, 75.9],
                "groups": [{"controller": "model", "pm25": 75.9, "sources": [{"source": "cams", "label": "CAMS model (Copernicus)", "pm25": 75.9}]}],
                "flags": [], "used": 1, "stale": []},
        "weather": {"now": {"temperature": 30.2, "feels_like": 32, "humidity": 41, "wind": 6.1, "wind_from": 34, "rain_mm": 0, "code": 1, "cloud": 10, "gusts": 12, "visibility_m": 9000},
                    "hours": [{"at": (at + timedelta(hours=index)).isoformat(), "temperature": 30, "rain_chance": 70 if index == 3 else 5, "rain_mm": 0, "humidity": 40, "wind": 6, "pm25": 80} for index in range(24)]},
    }


class WeatherToolTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = support.worker()
        support.client()

    def setUp(self):
        from app.agent import builtin, loop

        self.registry = builtin.registry(self.worker)
        self.loop = loop

    def tearDown(self):
        with self.worker.db_session() as connection:
            vault.put(connection, "weather.latest", None)

    async def ask(self, what):
        model = Script(reply("", ("get_weather", {"what": what})), reply("ok"))
        agent = self.loop.Agent(self.registry, self.worker.db_session, ask=model)
        await agent.turn(None, "weather?")
        return model.tool_results()[0]

    async def test_air_quality_from_a_fresh_reading(self):
        with self.worker.db_session() as connection:
            vault.put(connection, "weather.latest", cached(datetime.now(timezone.utc)))
        with patch("app.weather.service.refresh") as refresh:
            result = await self.ask("air_quality")
            refresh.assert_not_called()
        self.assertIn("152", result)
        self.assertIn("moderate", result)
        self.assertIn("one source", result)

    async def test_now_and_forecast(self):
        with self.worker.db_session() as connection:
            vault.put(connection, "weather.latest", cached(datetime.now(timezone.utc)))
        self.assertIn("30", await self.ask("now"))
        forecast = await self.ask("forecast")
        self.assertIn("70%", forecast)

    async def test_stale_reading_is_refreshed(self):
        with self.worker.db_session() as connection:
            vault.put(connection, "weather.latest", cached(datetime.now(timezone.utc) - timedelta(hours=2)))

        async def fake_refresh(connect, **kwargs):
            with connect() as connection:
                vault.put(connection, "weather.latest", {**cached(datetime.now(timezone.utc)), "air": {**cached(datetime.now(timezone.utc))["air"], "india_aqi": 201, "band": "poor"}})
            return {"new_alerts": []}

        with patch("app.weather.service.refresh", side_effect=fake_refresh):
            result = await self.ask("air_quality")
        self.assertIn("201", result)

    async def test_no_data_and_no_network(self):
        async def failing(connect, **kwargs):
            raise RuntimeError("offline")

        with patch("app.weather.service.refresh", side_effect=failing):
            result = await self.ask("now")
        self.assertIn("not available", result.lower())

    def test_show_knows_the_new_views(self):
        views = self.registry.get("show").parameters["properties"]["view"]["enum"]
        self.assertIn("weather", views)
        self.assertIn("feeds", views)


if __name__ == "__main__":
    unittest.main()
