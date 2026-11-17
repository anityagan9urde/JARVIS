"""Where air and weather readings come from. Each source is one function.

Every function takes an HTTP client from app.egress and the place, and returns
readings or raises SourceError. Coordinates are rounded to one decimal place,
about 10 km, before they leave the machine.
"""
from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import NamedTuple

import httpx

from .. import egress
from . import aqi
from .consensus import Reading

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
SENSOR_COMMUNITY = "https://data.sensor.community/airrohr/v1/filter/area={lat},{lon},{km}"
AIRGRADIENT = "https://api.airgradient.com/public/api/v1/world/locations/measures/current"
WAQI = "https://api.waqi.info"
OPENAQ = "https://api.openaq.org/v3"

KEYLESS_HOSTS = ("api.open-meteo.com", "air-quality-api.open-meteo.com", "data.sensor.community", "api.airgradient.com", "gibs.earthdata.nasa.gov")
KEYED_HOSTS = {"waqi": "api.waqi.info", "openaq": "api.openaq.org"}
ALL_HOSTS = KEYLESS_HOSTS + tuple(KEYED_HOSTS.values())

# WAQI does not say which version of the US index it reports. Its conversion predates
# EPA's 2024 revision, so this assumes the 2012 scale. See the phase 3 plan.
WAQI_SCALE = 2012
NEARBY_KM = 15
GOVERNMENT_WORDS = ("pollution control", "cpcb", "mpcb", "safar", "imd", "ministry", "government", "municipal")


class SourceError(Exception):
    pass


class Place(NamedTuple):
    name: str
    lat: float
    lon: float
    humidity: float | None
    keys: dict
    own_sensor: str


def rounded(value: float) -> float:
    """Round to one decimal place, about 10 km. Never send more precision than this."""
    return round(value, 1)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    to_radians = math.radians
    a = math.sin(to_radians(lat2 - lat1) / 2) ** 2 + math.cos(to_radians(lat1)) * math.cos(to_radians(lat2)) * math.sin(to_radians(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def _utc(text: str, assume_utc: bool = True) -> str:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat()


async def _get(client: httpx.AsyncClient, url: str, **kwargs):
    try:
        response = await client.get(url, **kwargs)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, egress.EgressBlocked, ValueError) as exc:
        raise SourceError(str(exc) or type(exc).__name__) from exc


def _shape(problem: Exception) -> SourceError:
    return SourceError(f"unexpected reply: {problem}")


# ---------------------------------------------------------------- air sources

async def open_meteo_air(client: httpx.AsyncClient, place: Place) -> list[Reading]:
    data = await _get(client, OPEN_METEO_AIR, params={
        "latitude": rounded(place.lat), "longitude": rounded(place.lon), "current": "pm2_5", "timezone": "GMT",
    })
    try:
        current = data["current"]
        return [Reading("cams", "CAMS model (Copernicus)", "model", float(current["pm2_5"]), _utc(current["time"]),
                        note="A model estimate for the area, not a sensor.")]
    except (KeyError, TypeError, ValueError) as exc:
        raise _shape(exc) from exc


async def sensor_community(client: httpx.AsyncClient, place: Place) -> list[Reading]:
    url = SENSOR_COMMUNITY.format(lat=rounded(place.lat), lon=rounded(place.lon), km=NEARBY_KM)
    data = await _get(client, url)
    if not isinstance(data, list):
        raise _shape(TypeError("expected a list"))
    readings = []
    for item in data:
        try:
            values = {value["value_type"]: value["value"] for value in item["sensordatavalues"]}
            if "P2" not in values:
                continue
            raw = float(values["P2"])
            lat, lon = float(item["location"]["latitude"]), float(item["location"]["longitude"])
            readings.append(Reading(
                f"sensor-community:{item['sensor']['id']}", f"Sensor.Community {item['sensor']['id']}", "citizen",
                aqi.dry_pm25(raw, place.humidity), _utc(item["timestamp"]), round(distance_km(place.lat, place.lon, lat, lon), 1),
                note=f"Raw {raw:g}, corrected for humidity.",
            ))
        except (KeyError, TypeError, ValueError):
            continue
    return readings


async def airgradient_public(client: httpx.AsyncClient, place: Place) -> list[Reading]:
    # The whole world map is downloaded and filtered here, so AirGradient never learns where you are.
    data = await _get(client, AIRGRADIENT, timeout=60.0)
    if not isinstance(data, list):
        raise _shape(TypeError("expected a list"))
    readings = []
    for item in data:
        try:
            if item.get("offline") or item.get("pm02") is None:
                continue
            lat, lon = float(item["latitude"]), float(item["longitude"])
            far = distance_km(place.lat, place.lon, lat, lon)
            if far > NEARBY_KM:
                continue
            raw = float(item["pm02"])
            readings.append(Reading(
                f"airgradient:{item['locationId']}", str(item.get("publicLocationName") or item.get("locationName") or "AirGradient"), "citizen",
                aqi.dry_pm25(raw, item.get("rhum")), _utc(item["timestamp"]), round(far, 1), note=f"Raw {raw:g}, corrected for humidity.",
            ))
        except (KeyError, TypeError, ValueError):
            continue
    return readings


def _controller(attributions) -> str:
    text = " ".join(str(item.get("name", "")) for item in attributions or [] if isinstance(item, dict)).lower()
    return "government" if any(word in text for word in GOVERNMENT_WORDS) else "citizen"


async def waqi(client: httpx.AsyncClient, place: Place) -> list[Reading]:
    token = place.keys.get("waqi")
    if not token:
        raise SourceError("no key: add a free WAQI token to use the government stations")
    span = 0.15
    lat, lon = rounded(place.lat), rounded(place.lon)
    bounds = await _get(client, f"{WAQI}/map/bounds", params={"latlng": f"{lat - span:.2f},{lon - span:.2f},{lat + span:.2f},{lon + span:.2f}", "token": token})
    if bounds.get("status") != "ok":
        raise SourceError(f"WAQI refused: {bounds.get('data')}")
    try:
        stations = sorted(bounds["data"], key=lambda item: distance_km(place.lat, place.lon, float(item["lat"]), float(item["lon"])))[:5]
    except (KeyError, TypeError, ValueError) as exc:
        raise _shape(exc) from exc

    async def one(station) -> Reading | None:
        feed = await _get(client, f"{WAQI}/feed/@{station['uid']}/", params={"token": token})
        if feed.get("status") != "ok":
            return None
        try:
            data = feed["data"]
            index = float(data["iaqi"]["pm25"]["v"])
            geo = data["city"]["geo"]
            return Reading(
                f"waqi:{station['uid']}", str(data["city"]["name"]), _controller(data.get("attributions")),
                aqi.pm25_from_us_aqi(index, version=WAQI_SCALE), _utc(data["time"]["iso"]),
                round(distance_km(place.lat, place.lon, float(geo[0]), float(geo[1])), 1),
                note=f"WAQI index {index:g}, turned back into a concentration.",
            )
        except (KeyError, TypeError, ValueError, IndexError):
            return None

    found = await asyncio.gather(*(one(station) for station in stations))
    return [reading for reading in found if reading is not None]


async def openaq(client: httpx.AsyncClient, place: Place) -> list[Reading]:
    key = place.keys.get("openaq")
    if not key:
        raise SourceError("no key: add a free OpenAQ key to use its stations")
    headers = {"X-API-Key": key}
    listing = await _get(client, f"{OPENAQ}/locations", params={
        "coordinates": f"{rounded(place.lat)},{rounded(place.lon)}", "radius": NEARBY_KM * 1000, "limit": 10,
    }, headers=headers)
    try:
        locations = [item for item in listing["results"] if any(s["parameter"]["name"] == "pm25" for s in item["sensors"])][:5]
    except (KeyError, TypeError) as exc:
        raise _shape(exc) from exc

    async def one(location) -> Reading | None:
        latest = await _get(client, f"{OPENAQ}/locations/{location['id']}/latest", headers=headers)
        try:
            sensor = next(s["id"] for s in location["sensors"] if s["parameter"]["name"] == "pm25")
            row = next(r for r in latest["results"] if r["sensorsId"] == sensor)
            raw = float(row["value"])
            monitor = bool(location.get("isMonitor"))
            where = location["coordinates"]
            return Reading(
                f"openaq:{location['id']}", str(location["name"]), "government" if monitor else "citizen",
                raw if monitor else aqi.dry_pm25(raw, place.humidity), _utc(row["datetime"]["utc"]),
                round(distance_km(place.lat, place.lon, float(where["latitude"]), float(where["longitude"])), 1),
                note=f"Via OpenAQ from {location.get('provider', {}).get('name', 'an unnamed provider')}." + ("" if monitor else " Corrected for humidity."),
            )
        except (KeyError, TypeError, ValueError, StopIteration):
            return None

    found = await asyncio.gather(*(one(location) for location in locations))
    return [reading for reading in found if reading is not None]


async def own_sensor(client: httpx.AsyncClient, place: Place) -> list[Reading]:
    """An AirGradient monitor on the home network, read through its local endpoint."""
    if not place.own_sensor:
        return []
    data = await _get(client, f"http://{place.own_sensor}/measures/current", timeout=8.0)
    try:
        if data.get("pm02Compensated") is not None:
            value = float(data["pm02Compensated"])
            note = "Corrected by the sensor itself."
        else:
            value = aqi.dry_pm25(float(data["pm02"]), data.get("rhum"))
            note = "Corrected for humidity."
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise _shape(exc) from exc
    return [Reading("own", "Your sensor", "own", value, datetime.now(timezone.utc).isoformat(), 0.0, note=note)]


AIR_SOURCES = {
    "cams": open_meteo_air,
    "waqi": waqi,
    "openaq": openaq,
    "sensor_community": sensor_community,
    "airgradient": airgradient_public,
    "own": own_sensor,
}


# ---------------------------------------------------------------- weather

async def forecast(client: httpx.AsyncClient, place: Place) -> dict:
    lat, lon = rounded(place.lat), rounded(place.lon)
    weather = await _get(client, OPEN_METEO, params={
        "latitude": lat, "longitude": lon, "timezone": "GMT", "forecast_hours": 24,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m,wind_gusts_10m,visibility",
        "hourly": "temperature_2m,precipitation_probability,precipitation,relative_humidity_2m,wind_speed_10m",
    })
    air = await _get(client, OPEN_METEO_AIR, params={"latitude": lat, "longitude": lon, "timezone": "GMT", "forecast_hours": 24, "hourly": "pm2_5"})
    try:
        current = weather["current"]
        hourly = weather["hourly"]
        pm_by_time = dict(zip(air["hourly"]["time"], air["hourly"]["pm2_5"]))
        hours = [{
            "at": _utc(moment),
            "temperature": hourly["temperature_2m"][index],
            "rain_chance": hourly["precipitation_probability"][index],
            "rain_mm": hourly["precipitation"][index],
            "humidity": hourly["relative_humidity_2m"][index],
            "wind": hourly["wind_speed_10m"][index],
            "pm25": pm_by_time.get(moment),
        } for index, moment in enumerate(hourly["time"])]
        return {
            "at": _utc(current["time"]),
            "now": {
                "temperature": current["temperature_2m"], "feels_like": current["apparent_temperature"],
                "humidity": current["relative_humidity_2m"], "rain_mm": current["precipitation"],
                "code": current["weather_code"], "cloud": current["cloud_cover"],
                "wind": current["wind_speed_10m"], "wind_from": current["wind_direction_10m"], "gusts": current["wind_gusts_10m"],
                "visibility_m": current["visibility"],
            },
            "hours": hours,
        }
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        raise _shape(exc) from exc


def grid_points(place: Place, size: int = 7, step: float = 0.2) -> tuple[list[float], list[float], list[float]]:
    """A grid around the place, on round coordinates, north row first."""
    lat, lon = rounded(place.lat), rounded(place.lon)
    half = (size - 1) / 2
    lats = [round(lat + (half - row) * step, 1) for row in range(size)]
    lons = [round(lon + (col - half) * step, 1) for col in range(size)]
    return lats, lons, [lats[-1], lons[0], lats[0], lons[-1]]


async def grid(client: httpx.AsyncClient, place: Place, size: int = 7) -> dict:
    """Wind and PM2.5 on a grid over the region, for the map."""
    lats, lons, bbox = grid_points(place, size)
    points_lat = ",".join(f"{value:.1f}" for value in lats for _ in lons)
    points_lon = ",".join(f"{value:.1f}" for _ in lats for value in lons)
    wind, air = await asyncio.gather(
        _get(client, OPEN_METEO, params={"latitude": points_lat, "longitude": points_lon, "current": "wind_speed_10m,wind_direction_10m"}),
        _get(client, OPEN_METEO_AIR, params={"latitude": points_lat, "longitude": points_lon, "current": "pm2_5"}),
    )
    try:
        u, v = [], []
        for item in wind:
            speed = float(item["current"]["wind_speed_10m"])
            blowing_from = math.radians(float(item["current"]["wind_direction_10m"]))
            # Meteorological direction is where the wind comes from. u is eastward, v is northward.
            u.append(-speed * math.sin(blowing_from))
            v.append(-speed * math.cos(blowing_from))
        pm25 = [item["current"].get("pm2_5") for item in air]
    except (KeyError, TypeError, ValueError) as exc:
        raise _shape(exc) from exc
    if len(u) != size * size or len(pm25) != size * size:
        raise SourceError("the grid came back the wrong size")
    return {"rows": size, "cols": size, "bbox": bbox, "u": u, "v": v, "pm25": pm25, "at": datetime.now(timezone.utc).isoformat()}
