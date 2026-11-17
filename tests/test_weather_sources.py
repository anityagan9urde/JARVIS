import json
import unittest
from urllib.parse import parse_qs, urlsplit

import httpx

import support  # noqa: F401
from app import egress
from app.weather import aqi, sources

PLACE = sources.Place(name="Mulund", lat=19.17, lon=72.96, humidity=70.0, keys={}, own_sensor="")


class Recorder:
    def __init__(self, routes):
        self.routes = routes
        self.urls = []
        self.headers = []

    def __call__(self, request):
        self.urls.append(str(request.url))
        self.headers.append(dict(request.headers))
        for match, response in self.routes:
            if match in str(request.url):
                return response(request) if callable(response) else response
        raise AssertionError("unexpected request " + str(request.url))


def client(recorder):
    saved = set(egress.ALLOWED_HOSTS)
    for host in sources.ALL_HOSTS:
        egress.allow(host)
    egress.allow("192.168.1.50")
    made = egress.client(transport=httpx.MockTransport(recorder))
    made.restore = lambda: (egress.ALLOWED_HOSTS.clear(), egress.ALLOWED_HOSTS.update(saved))
    return made


class SourceTests(unittest.IsolatedAsyncioTestCase):
    async def run_source(self, function, routes, place=PLACE):
        recorder = Recorder(routes)
        session = client(recorder)
        try:
            async with session:
                return await function(session, place), recorder
        finally:
            session.restore()

    async def test_open_meteo_air(self):
        body = {"current": {"time": "2026-11-17T05:00", "pm2_5": 88.9, "us_aqi": 165}}
        readings, recorder = await self.run_source(sources.open_meteo_air, [("air-quality-api.open-meteo.com", httpx.Response(200, json=body))])
        self.assertEqual(len(readings), 1)
        reading = readings[0]
        self.assertEqual((reading.source, reading.controller, reading.pm25), ("cams", "model", 88.9))
        self.assertTrue(reading.at.startswith("2026-11-17T05:00"))
        query = parse_qs(urlsplit(recorder.urls[0]).query)
        self.assertEqual((query["latitude"], query["longitude"]), (["19.2"], ["73.0"]))

    async def test_sensor_community_corrects_for_humidity(self):
        body = [
            {"location": {"latitude": "19.18", "longitude": "72.95"}, "sensor": {"id": 77, "sensor_type": {"name": "SDS011"}}, "timestamp": "2026-11-17 05:01:02",
             "sensordatavalues": [{"value_type": "P1", "value": "60.0"}, {"value_type": "P2", "value": "40.0"}]},
            {"location": {"latitude": "19.18", "longitude": "72.95"}, "sensor": {"id": 78, "sensor_type": {"name": "DHT22"}}, "timestamp": "2026-11-17 05:01:02",
             "sensordatavalues": [{"value_type": "humidity", "value": "70"}]},
            {"location": {"latitude": "19.18", "longitude": "72.95"}, "sensor": {"id": 79, "sensor_type": {"name": "SDS011"}}, "timestamp": "2026-11-17 05:01:02",
             "sensordatavalues": [{"value_type": "P2", "value": "not a number"}]},
        ]
        readings, recorder = await self.run_source(sources.sensor_community, [("data.sensor.community", httpx.Response(200, json=body))])
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0].controller, "citizen")
        self.assertAlmostEqual(readings[0].pm25, aqi.dry_pm25(40.0, 70.0), places=3)
        self.assertEqual(readings[0].at, "2026-11-17T05:01:02+00:00")
        self.assertIn("area=19.2,73.0,15", recorder.urls[0])
        self.assertLess(readings[0].distance_km, 3)

    async def test_airgradient_filters_locally_and_sends_no_location(self):
        body = [
            {"locationId": 1, "locationName": "Far away", "latitude": 51.5, "longitude": -0.1, "pm02": 9, "rhum": 50, "timestamp": "2026-11-17T05:00:00.000Z", "offline": False},
            {"locationId": 2, "locationName": "Thane school", "latitude": 19.20, "longitude": 72.98, "pm02": 70, "rhum": 60, "timestamp": "2026-11-17T05:00:00.000Z", "offline": False},
            {"locationId": 3, "locationName": "Offline one", "latitude": 19.19, "longitude": 72.97, "pm02": 10, "rhum": 60, "timestamp": "2026-11-17T05:00:00.000Z", "offline": True},
        ]
        readings, recorder = await self.run_source(sources.airgradient_public, [("api.airgradient.com", httpx.Response(200, json=body))])
        self.assertEqual([reading.label for reading in readings], ["Thane school"])
        self.assertAlmostEqual(readings[0].pm25, aqi.dry_pm25(70, 60), places=3)
        self.assertNotIn("19.", recorder.urls[0])

    async def test_waqi_needs_a_key(self):
        with self.assertRaises(sources.SourceError) as caught:
            await self.run_source(sources.waqi, [])
        self.assertIn("key", str(caught.exception))

    async def test_waqi_converts_the_index_and_reads_the_operator(self):
        place = PLACE._replace(keys={"waqi": "secret-token"})
        bounds = {"status": "ok", "data": [
            {"uid": 13812, "lat": 19.175, "lon": 72.95, "station": {"name": "Mulund West, Mumbai"}},
            {"uid": 99, "lat": 19.30, "lon": 73.10, "station": {"name": "Community sensor"}},
        ]}
        station = {"status": "ok", "data": {"idx": 13812, "city": {"name": "Mulund West, Mumbai", "geo": [19.175, 72.95]},
                                             "iaqi": {"pm25": {"v": 165}}, "time": {"iso": "2026-11-17T10:00:00+05:30"},
                                             "attributions": [{"name": "CPCB - India Central Pollution Control Board"}]}}
        community = {"status": "ok", "data": {"idx": 99, "city": {"name": "Community sensor", "geo": [19.30, 73.10]},
                                               "iaqi": {"pm25": {"v": 120}}, "time": {"iso": "2026-11-17T10:00:00+05:30"},
                                               "attributions": [{"name": "Some volunteer network"}]}}
        readings, recorder = await self.run_source(sources.waqi, [
            ("/map/bounds", httpx.Response(200, json=bounds)),
            ("/feed/@13812", httpx.Response(200, json=station)),
            ("/feed/@99", httpx.Response(200, json=community)),
        ], place)
        by_label = {reading.label: reading for reading in readings}
        government = by_label["Mulund West, Mumbai"]
        self.assertEqual(government.controller, "government")
        self.assertAlmostEqual(government.pm25, aqi.pm25_from_us_aqi(165, version=sources.WAQI_SCALE), places=3)
        self.assertEqual(government.at, "2026-11-17T04:30:00+00:00")
        self.assertEqual(by_label["Community sensor"].controller, "citizen")
        self.assertTrue(all("token=secret-token" in url for url in recorder.urls))

    async def test_waqi_error_status_raises(self):
        place = PLACE._replace(keys={"waqi": "bad"})
        with self.assertRaises(sources.SourceError) as caught:
            await self.run_source(sources.waqi, [("/map/bounds", httpx.Response(200, json={"status": "error", "data": "Invalid key"}))], place)
        self.assertIn("Invalid key", str(caught.exception))

    async def test_openaq(self):
        place = PLACE._replace(keys={"openaq": "k-123"})
        locations = {"results": [
            {"id": 8172, "name": "Mulund West, Mumbai - MPCB", "isMonitor": True, "coordinates": {"latitude": 19.175, "longitude": 72.95},
             "provider": {"name": "CPCB"}, "sensors": [{"id": 1, "parameter": {"name": "pm10"}}, {"id": 2, "parameter": {"name": "pm25", "units": "µg/m³"}}]},
            {"id": 9000, "name": "Low cost unit", "isMonitor": False, "coordinates": {"latitude": 19.2, "longitude": 72.99},
             "provider": {"name": "AirGradient"}, "sensors": [{"id": 5, "parameter": {"name": "pm25", "units": "µg/m³"}}]},
        ]}
        latest_8172 = {"results": [{"sensorsId": 1, "value": 140.0, "datetime": {"utc": "2026-11-17T04:00:00Z"}},
                                   {"sensorsId": 2, "value": 62.5, "datetime": {"utc": "2026-11-17T04:00:00Z"}}]}
        latest_9000 = {"results": [{"sensorsId": 5, "value": 80.0, "datetime": {"utc": "2026-11-17T04:30:00Z"}}]}
        readings, recorder = await self.run_source(sources.openaq, [
            ("/v3/locations/8172/latest", httpx.Response(200, json=latest_8172)),
            ("/v3/locations/9000/latest", httpx.Response(200, json=latest_9000)),
            ("/v3/locations?", httpx.Response(200, json=locations)),
        ], place)
        by_label = {reading.label: reading for reading in readings}
        self.assertEqual(by_label["Mulund West, Mumbai - MPCB"].controller, "government")
        self.assertEqual(by_label["Mulund West, Mumbai - MPCB"].pm25, 62.5)
        self.assertEqual(by_label["Low cost unit"].controller, "citizen")
        self.assertAlmostEqual(by_label["Low cost unit"].pm25, aqi.dry_pm25(80.0, 70.0), places=3)
        self.assertTrue(all(headers.get("x-api-key") == "k-123" for headers in recorder.headers))
        self.assertIn("coordinates=19.2,73.0", recorder.urls[0].replace("%2C", ","))
        with self.assertRaises(sources.SourceError):
            await self.run_source(sources.openaq, [])

    async def test_own_airgradient_sensor(self):
        place = PLACE._replace(own_sensor="192.168.1.50")
        readings, recorder = await self.run_source(sources.own_sensor, [("192.168.1.50/measures/current", httpx.Response(200, json={"pm02": 48, "rhum": 80}))], place)
        self.assertEqual((readings[0].controller, readings[0].label), ("own", "Your sensor"))
        self.assertAlmostEqual(readings[0].pm25, aqi.dry_pm25(48, 80), places=3)
        readings, _ = await self.run_source(sources.own_sensor, [("192.168.1.50", httpx.Response(200, json={"pm02": 48, "pm02Compensated": 31, "rhum": 80}))], place)
        self.assertEqual(readings[0].pm25, 31)
        empty, _ = await self.run_source(sources.own_sensor, [], PLACE)
        self.assertEqual(empty, [])

    async def test_failures_become_source_errors(self):
        for response in (httpx.Response(500), httpx.Response(200, text="not json"), httpx.Response(200, json={"unexpected": True})):
            with self.assertRaises(sources.SourceError):
                await self.run_source(sources.open_meteo_air, [("open-meteo", response)])

    async def test_forecast(self):
        body = {
            "current": {"time": "2026-11-17T05:15", "temperature_2m": 29.7, "relative_humidity_2m": 42, "apparent_temperature": 30.1, "precipitation": 0.0,
                        "weather_code": 1, "cloud_cover": 12, "wind_speed_10m": 5.4, "wind_direction_10m": 300, "wind_gusts_10m": 11, "visibility": 14940},
            "hourly": {"time": ["2026-11-17T05:00", "2026-11-17T06:00"], "temperature_2m": [29.5, 30.4], "precipitation_probability": [0, 70],
                       "precipitation": [0, 1.2], "relative_humidity_2m": [43, 40], "wind_speed_10m": [5, 7]},
        }
        air = {"hourly": {"time": ["2026-11-17T05:00", "2026-11-17T06:00"], "pm2_5": [88.0, 92.5]}}
        recorder = Recorder([("air-quality-api", httpx.Response(200, json=air)), ("api.open-meteo.com", httpx.Response(200, json=body))])
        session = client(recorder)
        try:
            async with session:
                result = await sources.forecast(session, PLACE)
        finally:
            session.restore()
        self.assertEqual(result["now"]["temperature"], 29.7)
        self.assertEqual(result["now"]["humidity"], 42)
        self.assertEqual(result["hours"][1], {"at": "2026-11-17T06:00:00+00:00", "temperature": 30.4, "rain_chance": 70, "rain_mm": 1.2, "humidity": 40, "wind": 7, "pm25": 92.5})

    async def test_grid(self):
        def answer(request):
            query = parse_qs(urlsplit(str(request.url)).query)
            count = len(query["latitude"][0].split(","))
            if "air-quality" in str(request.url):
                return httpx.Response(200, json=[{"current": {"pm2_5": 50 + index}} for index in range(count)])
            return httpx.Response(200, json=[{"current": {"wind_speed_10m": 10, "wind_direction_10m": 270}} for _ in range(count)])

        recorder = Recorder([("open-meteo", answer)])
        session = client(recorder)
        try:
            async with session:
                field = await sources.grid(session, PLACE)
        finally:
            session.restore()
        self.assertEqual((field["rows"], field["cols"]), (7, 7))
        self.assertEqual(field["bbox"], [18.6, 72.4, 19.8, 73.6])
        self.assertEqual(len(field["u"]), 49)
        self.assertAlmostEqual(field["u"][0], 10, places=6)
        self.assertAlmostEqual(field["v"][0], 0, places=6)
        self.assertEqual(field["pm25"][3], 53)
        latitudes = parse_qs(urlsplit(recorder.urls[0]).query)["latitude"][0].split(",")
        self.assertEqual(latitudes[0], "19.8")
        self.assertTrue(all(len(value.split(".")[1]) == 1 for value in latitudes))


if __name__ == "__main__":
    unittest.main()
