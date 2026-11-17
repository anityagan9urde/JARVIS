import json
import sqlite3
import unittest
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import httpx

import support
from app import egress, vault
from app.weather import service, sources

T0 = datetime(2026, 11, 17, 6, 0, tzinfo=timezone.utc)


def hour_list(start, values):
    return [(start + timedelta(hours=index)).strftime("%Y-%m-%dT%H:%M") for index in range(len(values))]


class World:
    """Fake versions of every outside service, with values a test can change."""

    def __init__(self):
        self.cams = 80.0
        self.waqi_index = None
        self.rain = [0] * 24
        self.down = set()
        self.requests = []
        self.now = T0

    def handler(self, request):
        url = str(request.url)
        self.requests.append(url)
        for name in self.down:
            if name in url:
                raise httpx.ConnectError("offline")
        stamp = self.now.strftime("%Y-%m-%dT%H:%M")
        if "air-quality-api" in url and "hourly=pm2_5" in url:
            times = hour_list(self.now, [0] * 24)
            return httpx.Response(200, json={"hourly": {"time": times, "pm2_5": [self.cams] * 24}})
        if "air-quality-api" in url:
            return httpx.Response(200, json={"current": {"time": stamp, "pm2_5": self.cams}})
        if "api.open-meteo.com" in url:
            times = hour_list(self.now, self.rain)
            return httpx.Response(200, json={
                "current": {"time": stamp, "temperature_2m": 30, "relative_humidity_2m": 60, "apparent_temperature": 32, "precipitation": 0,
                            "weather_code": 1, "cloud_cover": 10, "wind_speed_10m": 6, "wind_direction_10m": 300, "wind_gusts_10m": 12, "visibility": 9000},
                "hourly": {"time": times, "temperature_2m": [30] * 24, "precipitation_probability": self.rain, "precipitation": [0] * 24,
                           "relative_humidity_2m": [60] * 24, "wind_speed_10m": [6] * 24},
            })
        if "data.sensor.community" in url or "api.airgradient.com" in url:
            return httpx.Response(200, json=[])
        if "/map/bounds" in url:
            return httpx.Response(200, json={"status": "ok", "data": [{"uid": 1, "lat": 19.175, "lon": 72.95, "station": {"name": "Mulund West"}}]})
        if "/feed/@1" in url:
            if self.waqi_index is None:
                return httpx.Response(200, json={"status": "error", "data": "no data"})
            stamp_local = self.now.isoformat()
            return httpx.Response(200, json={"status": "ok", "data": {"city": {"name": "Mulund West", "geo": [19.175, 72.95]}, "iaqi": {"pm25": {"v": self.waqi_index}},
                                                                       "time": {"iso": stamp_local}, "attributions": [{"name": "MPCB"}]}})
        raise AssertionError("unexpected request " + url)

    def client_factory(self, **kwargs):
        return egress.client(transport=httpx.MockTransport(self.handler), **kwargs)


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = support.temp_path(f"weather-{uuid.uuid4().hex}.sqlite3")
        self.world = World()
        self.saved_hosts = set(egress.ALLOWED_HOSTS)

        @contextmanager
        def connect():
            connection = sqlite3.connect(self.path)
            connection.row_factory = sqlite3.Row
            try:
                yield connection
                connection.commit()
            finally:
                connection.close()

        self.connect = connect
        with connect() as connection:
            vault.setup(connection)
            service.setup(connection)
        service.reset_memory()
        import shutil
        from app import paths
        shutil.rmtree(paths.subdir("weather"), ignore_errors=True)

    def tearDown(self):
        egress.ALLOWED_HOSTS.clear()
        egress.ALLOWED_HOSTS.update(self.saved_hosts)
        service.reset_memory()

    async def refresh(self):
        return await service.refresh(self.connect, client_factory=self.world.client_factory, now=lambda: self.world.now)

    def test_settings_round_trip_hides_keys(self):
        with self.connect() as connection:
            public = service.public_settings(connection)
            self.assertEqual((public["name"], public["lat"], public["lon"]), ("Mulund, Mumbai", 19.17, 72.96))
            self.assertEqual(public["keys"], {"waqi": False, "openaq": False})
            service.save_settings(connection, {"keys": {"waqi": "tok-SECRET-1"}, "own_sensor": "192.168.1.50", "name": "Home"})
            public = service.public_settings(connection)
        self.assertEqual(public["keys"], {"waqi": True, "openaq": False})
        self.assertEqual((public["own_sensor"], public["name"]), ("192.168.1.50", "Home"))
        self.assertNotIn("tok-SECRET-1", json.dumps(public))
        self.assertNotIn(b"tok-SECRET-1", self.path.read_bytes())
        self.assertIn("api.waqi.info", egress.ALLOWED_HOSTS)
        self.assertIn("192.168.1.50", egress.ALLOWED_HOSTS)
        self.assertNotIn("api.openaq.org", egress.ALLOWED_HOSTS)
        with self.connect() as connection:
            service.save_settings(connection, {"keys": {"waqi": ""}, "own_sensor": ""})
        self.assertNotIn("api.waqi.info", egress.ALLOWED_HOSTS)
        self.assertNotIn("192.168.1.50", egress.ALLOWED_HOSTS)

    def test_settings_validation(self):
        for bad in ({"lat": 200}, {"lon": "east"}, {"name": "x" * 200}, {"own_sensor": "http://evil/"}, {"own_sensor": "a b"},
                    {"keys": {"waqi": "x" * 500}}, {"keys": {"unknown": "x"}}, {"keys": "nope"}):
            with self.connect() as connection:
                with self.assertRaises(ValueError, msg=bad):
                    service.save_settings(connection, bad)

    async def test_refresh_stores_readings_and_builds_the_consensus(self):
        result = await self.refresh()
        self.assertEqual(result["air"]["pm25"], 80.0)
        self.assertEqual(result["air"]["agreement"], "single")
        self.assertEqual(result["weather"]["now"]["temperature"], 30)
        self.assertEqual(result["sources"]["cams"]["status"], "ok")
        self.assertEqual(result["sources"]["waqi"]["status"], "no key")
        with self.connect() as connection:
            stored = connection.execute("SELECT source, pm25 FROM air_readings").fetchall()
        self.assertEqual([tuple(row) for row in stored], [("cams", 80.0)])
        self.assertTrue(all("19.2" in url or "area=19.2" in url or "airgradient" in url or "," in url for url in self.world.requests))

    async def test_every_source_failing_keeps_the_last_good_reading(self):
        await self.refresh()
        self.world.down = {"open-meteo", "sensor.community", "airgradient"}
        self.world.now = T0 + timedelta(minutes=40)
        result = await self.refresh()
        self.assertEqual(result["air"]["pm25"], 80.0)
        self.assertTrue(result["air_is_old"])
        self.assertEqual(result["sources"]["cams"]["status"], "failed")
        self.assertIn("offline", result["sources"]["cams"]["detail"])
        with self.connect() as connection:
            latest = service.latest(connection, now=lambda: self.world.now)
        self.assertEqual(latest["age_minutes"], 40)

    async def test_first_refresh_with_no_network(self):
        self.world.down = {"open-meteo", "sensor.community", "airgradient"}
        result = await self.refresh()
        self.assertEqual(result["air"]["agreement"], "none")
        self.assertIsNone(result["weather"])
        with self.connect() as connection:
            self.assertEqual(service.latest(connection)["air"]["agreement"], "none")

    async def test_flatline_flag(self):
        with self.connect() as connection:
            service.save_settings(connection, {"keys": {"waqi": "tok"}})
        self.world.waqi_index = 150
        for step in range(4):
            self.world.now = T0 + timedelta(hours=step)
            self.world.cams = 70 + step * 3
            result = await self.refresh()
        flags = [flag for flag in result["air"]["flags"] if flag["kind"] == "flat"]
        self.assertEqual(len(flags), 1)
        self.assertIn("Mulund West", flags[0]["detail"])

    async def test_silent_station_during_poor_air(self):
        with self.connect() as connection:
            service.save_settings(connection, {"keys": {"waqi": "tok"}})
        self.world.waqi_index = 160
        await self.refresh()
        self.world.now = T0 + timedelta(hours=5)
        self.world.waqi_index = None
        self.world.cams = 140
        result = await self.refresh()
        self.assertEqual(result["air"]["band"], "very poor")
        kinds = {flag["kind"] for flag in result["air"]["flags"]}
        self.assertIn("silent", kinds)

    async def test_alerts_raised_once(self):
        await self.refresh()
        self.world.now = T0 + timedelta(minutes=30)
        self.world.cams = 100
        result = await self.refresh()
        air_alerts = [alert for alert in result["alerts"] if alert["kind"] == "air"]
        self.assertEqual(len(air_alerts), 1)
        self.assertIn("poor", air_alerts[0]["text"])
        self.world.now = T0 + timedelta(minutes=60)
        result = await self.refresh()
        self.assertEqual(len([alert for alert in result["alerts"] if alert["kind"] == "air"]), 1)
        self.world.rain = [0, 70] + [0] * 22
        self.world.now = T0 + timedelta(minutes=90)
        await self.refresh()
        self.world.now = T0 + timedelta(minutes=120)
        result = await self.refresh()
        rain = [alert for alert in result["alerts"] if alert["kind"] == "rain"]
        self.assertEqual(len(rain), 1)
        self.assertIn("rain", rain[0]["text"].lower())

    async def test_field_is_cached(self):
        calls = []

        def handler(request):
            calls.append(str(request.url))
            count = len(httpx.URL(str(request.url)).params["latitude"].split(","))
            if "air-quality" in str(request.url):
                return httpx.Response(200, json=[{"current": {"pm2_5": 40}}] * count)
            return httpx.Response(200, json=[{"current": {"wind_speed_10m": 8, "wind_direction_10m": 90}}] * count)

        factory = lambda **kwargs: egress.client(transport=httpx.MockTransport(handler), **kwargs)
        first = await service.field(self.connect, client_factory=factory, now=lambda: T0)
        second = await service.field(self.connect, client_factory=factory, now=lambda: T0 + timedelta(minutes=20))
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 2)
        await service.field(self.connect, client_factory=factory, now=lambda: T0 + timedelta(minutes=70))
        self.assertEqual(len(calls), 4)

    async def test_satellite_is_cached_on_disk(self):
        calls = []
        jpeg = b"\xff\xd8\xff\xe0" + b"x" * 9000

        def handler(request):
            calls.append(str(request.url))
            self.assertIn("gibs.earthdata.nasa.gov", str(request.url))
            return httpx.Response(200, content=jpeg, headers={"Content-Type": "image/jpeg"})

        factory = lambda **kwargs: egress.client(transport=httpx.MockTransport(handler), **kwargs)
        first = await service.satellite(self.connect, "true_colour", client_factory=factory, now=lambda: T0)
        self.assertTrue(first["image"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(first["date"], "2026-11-16")
        self.assertIn("BBOX=18.6,72.4,19.8,73.6", calls[0])
        await service.satellite(self.connect, "true_colour", client_factory=factory, now=lambda: T0)
        self.assertEqual(len(calls), 1)
        with self.assertRaises(ValueError):
            await service.satellite(self.connect, "../../etc", client_factory=factory, now=lambda: T0)

    async def test_satellite_skips_blank_layers_and_days(self):
        asked = []

        def handler(request):
            url = str(request.url)
            asked.append(url)
            real = "MODIS_Terra" in url and "TIME=2026-11-15" in url
            return httpx.Response(200, content=b"\xff\xd8" + (b"x" * 9000 if real else b"\x00" * 900), headers={"Content-Type": "image/jpeg"})

        factory = lambda **kwargs: egress.client(transport=httpx.MockTransport(handler), **kwargs)
        image = await service.satellite(self.connect, "true_colour", client_factory=factory, now=lambda: T0)
        self.assertEqual(image["date"], "2026-11-15")
        self.assertIn("Terra", image["source"])
        self.assertIn("VIIRS_NOAA20", asked[0])

    async def test_satellite_with_nothing_but_blanks(self):
        factory = lambda **kwargs: egress.client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"\xff\xd8" + b"\x00" * 900, headers={"Content-Type": "image/jpeg"})), **kwargs)
        with self.assertRaises(service.WeatherUnavailable):
            await service.satellite(self.connect, "true_colour", client_factory=factory, now=lambda: T0)

    async def test_satellite_rejects_non_images(self):
        factory = lambda **kwargs: egress.client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<xml>error</xml>", headers={"Content-Type": "text/xml"})), **kwargs)
        with self.assertRaises(service.WeatherUnavailable):
            await service.satellite(self.connect, "aerosol", client_factory=factory, now=lambda: T0)

    async def test_briefing_line(self):
        with self.connect() as connection:
            self.assertIsNone(service.briefing_line(connection))
        self.world.rain = [0, 0, 80] + [0] * 21
        await self.refresh()
        with self.connect() as connection:
            line = service.briefing_line(connection)
        self.assertIn("India AQI 166", line)  # PM2.5 80 on the Indian scale
        self.assertIn("30", line)
        self.assertIn("80%", line)


class WeatherApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = support.client()

    def test_endpoints(self):
        headers = support.HEADERS
        body = self.client.get("/weather", headers=headers).json()
        self.assertIn("air", body)
        settings = self.client.get("/weather/settings", headers=headers).json()
        self.assertEqual(settings["name"], "Mulund, Mumbai")
        bad = self.client.post("/weather/settings", headers=headers, json={"lat": 999})
        self.assertEqual(bad.status_code, 422)
        self.assertEqual(self.client.get("/weather/satellite?layer=bogus", headers=headers).status_code, 422)
        for path in ("/weather", "/weather/settings", "/weather/field"):
            self.assertEqual(self.client.get(path).status_code, 401, path)

    def test_briefing_includes_weather_when_known(self):
        worker = support.worker()
        with worker.db_session() as connection:
            vault.put(connection, "weather.latest", {
                "at": T0.isoformat(), "place": "Mulund, Mumbai", "air_is_old": False, "sources": {}, "alerts": [],
                "air": {"pm25": 85.2, "india_aqi": 184, "us_aqi": 172, "band": "moderate", "agreement": "single", "spread": [85.2, 85.2], "groups": [], "flags": [], "used": 1, "stale": []},
                "weather": {"now": {"temperature": 30, "feels_like": 32, "humidity": 60}, "hours": [{"rain_chance": 10}]},
            })
            text = worker.mission_output(connection, "briefing")
            vault.put(connection, "weather.latest", None)
        self.assertIn("India AQI 184", text)


if __name__ == "__main__":
    unittest.main()
