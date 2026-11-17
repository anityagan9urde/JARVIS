"""The weather service: settings, polling, history, flags, alerts and the map.

It keeps the last good reading of everything, so a network failure never
leaves the owner with nothing; it says how old the reading is instead.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from statistics import median

import httpx

from .. import egress, paths, vault
from . import sources
from .consensus import Reading, combine

DEFAULTS = {"name": "Mulund, Mumbai", "lat": 19.17, "lon": 72.96, "keys": {}, "own_sensor": ""}
KEY_NAMES = ("waqi", "openaq")
HOST = re.compile(r"^[A-Za-z0-9.\-]{1,253}(:\d{1,5})?$")
BANDS = ["good", "satisfactory", "moderate", "poor", "very poor", "severe"]
# Each layer lists satellites to try in order. On 2026-11-17 VIIRS SNPP came back black for
# Mumbai while NOAA-20 and Terra had real pictures, so a blank image falls through to the next.
LAYERS = {
    "true_colour": (["VIIRS_NOAA20_CorrectedReflectance_TrueColor", "MODIS_Terra_CorrectedReflectance_TrueColor",
                     "MODIS_Aqua_CorrectedReflectance_TrueColor", "VIIRS_SNPP_CorrectedReflectance_TrueColor"], "image/jpeg", "jpg"),
    "aerosol": (["MODIS_Combined_Value_Added_AOD"], "image/png", "png"),
}
# A 768 pixel true-colour JPEG of real ground is tens of kilobytes; an empty frame is a few.
BLANK_JPEG_BYTES = 8000
LAYER_WORDS = {"VIIRS_NOAA20": "NOAA-20", "MODIS_Terra": "Terra", "MODIS_Aqua": "Aqua", "VIIRS_SNPP": "Suomi NPP", "MODIS_Combined": "Terra and Aqua"}
GIBS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
FIELD_MINUTES = 60
FLAT_COUNT = 4
RAIN_CHANCE = 60
RAIN_REPEAT_HOURS = 6
SOURCE_SECONDS = 75

_own_host: str | None = None


class WeatherUnavailable(Exception):
    pass


def reset_memory() -> None:
    global _own_host
    _own_host = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def setup(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS air_readings (
            id INTEGER PRIMARY KEY, fetched_at TEXT NOT NULL, source TEXT NOT NULL, label TEXT NOT NULL,
            controller TEXT NOT NULL, pm25 REAL NOT NULL, at TEXT NOT NULL, distance_km REAL);
        CREATE INDEX IF NOT EXISTS air_readings_source ON air_readings (source, id);
        CREATE TABLE IF NOT EXISTS weather_alerts (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL);
        """
    )


# ---------------------------------------------------------------- settings

def settings(connection: sqlite3.Connection) -> dict:
    stored = vault.get(connection, "weather.settings", {}) or {}
    merged = {**DEFAULTS, **stored}
    merged["keys"] = {name: value for name, value in (stored.get("keys") or {}).items() if name in KEY_NAMES and value}
    return merged


def public_settings(connection: sqlite3.Connection) -> dict:
    current = settings(connection)
    return {"name": current["name"], "lat": current["lat"], "lon": current["lon"], "own_sensor": current["own_sensor"],
            "keys": {name: bool(current["keys"].get(name)) for name in KEY_NAMES}}


def save_settings(connection: sqlite3.Connection, patch: dict) -> dict:
    current = settings(connection)
    if "name" in patch:
        name = str(patch["name"]).strip()
        if not name or len(name) > 80:
            raise ValueError("The place name must be 1 to 80 characters.")
        current["name"] = name
    for field, limit in (("lat", 90), ("lon", 180)):
        if field in patch:
            value = patch[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not -limit <= value <= limit:
                raise ValueError(f"{field} must be a number between -{limit} and {limit}.")
            current[field] = float(value)
    if "own_sensor" in patch:
        address = str(patch["own_sensor"] or "").strip()
        if address and not HOST.match(address):
            raise ValueError("Give the sensor's address on your network, like 192.168.1.50.")
        current["own_sensor"] = address
    if "keys" in patch:
        if not isinstance(patch["keys"], dict):
            raise ValueError("keys must be an object.")
        for name, value in patch["keys"].items():
            if name not in KEY_NAMES:
                raise ValueError(f"Unknown key: {name}")
            text = str(value or "").strip()
            if len(text) > 200:
                raise ValueError("That key is too long.")
            if text:
                current["keys"][name] = text
            else:
                current["keys"].pop(name, None)
    vault.put(connection, "weather.settings", current)
    apply_egress(current)
    return current


def apply_egress(current: dict) -> None:
    """Allow exactly the hosts the current settings need."""
    global _own_host
    for host in sources.KEYLESS_HOSTS:
        egress.allow(host)
    for name, host in sources.KEYED_HOSTS.items():
        if current["keys"].get(name):
            egress.allow(host)
        else:
            egress.ALLOWED_HOSTS.discard(host)
    own = current["own_sensor"].split(":")[0].lower() if current["own_sensor"] else None
    if _own_host and _own_host != own:
        egress.ALLOWED_HOSTS.discard(_own_host)
    if own:
        egress.allow(own)
    _own_host = own


def _place(current: dict, humidity: float | None) -> sources.Place:
    return sources.Place(current["name"], current["lat"], current["lon"], humidity, dict(current["keys"]), current["own_sensor"])


# ---------------------------------------------------------------- refreshing

async def _run_source(name: str, function, client, place) -> tuple[str, list[Reading], dict]:
    try:
        found = await asyncio.wait_for(function(client, place), SOURCE_SECONDS)
    except sources.SourceError as exc:
        text = str(exc)
        if text.startswith("no key"):
            return name, [], {"status": "no key", "detail": text}
        return name, [], {"status": "failed", "detail": text}
    except asyncio.TimeoutError:
        return name, [], {"status": "failed", "detail": "no answer in time"}
    if name == "own" and not place.own_sensor:
        return name, [], {"status": "not set"}
    return name, found, {"status": "ok", "count": len(found)}


def _history_flags(connection: sqlite3.Connection, readings: list[Reading], air: dict, now: datetime) -> list[dict]:
    flags = []
    for reading in readings:
        if reading.controller == "model":
            continue
        # This reading is not stored yet, so it counts as the newest of the run.
        values = [reading.pm25] + [row[0] for row in connection.execute(
            "SELECT pm25 FROM air_readings WHERE source = ? ORDER BY id DESC LIMIT ?", (reading.source, FLAT_COUNT - 1))]
        if len(values) == FLAT_COUNT and len(set(values)) == 1:
            flags.append({"source": reading.source, "kind": "flat",
                          "detail": f"{reading.label} has reported exactly {values[0]:g} for its last {FLAT_COUNT} readings."})
    if air.get("band") in BANDS[3:]:
        present = {reading.source for reading in readings if reading.at >= (now - timedelta(hours=3)).isoformat()}
        since = (now - timedelta(hours=24)).isoformat()
        for source, label, last in connection.execute(
            "SELECT source, label, MAX(at) FROM air_readings WHERE controller = 'government' AND fetched_at >= ? GROUP BY source", (since,)):
            if source not in present:
                hours = max(1, round((now - datetime.fromisoformat(last)).total_seconds() / 3600))
                flags.append({"source": source, "kind": "silent",
                              "detail": f"{label} has not reported for {hours} hours while the air is {air['band']}."})
    return flags


def _alerts(connection: sqlite3.Connection, previous: dict | None, air: dict, weather: dict | None, now: datetime) -> list[dict]:
    raised = []

    def raise_alert(kind: str, text: str):
        alert = {"id": uuid.uuid4().hex, "created_at": now.isoformat(), "kind": kind, "text": text}
        connection.execute("INSERT INTO weather_alerts (id, created_at, kind, text) VALUES (?, ?, ?, ?)", (alert["id"], alert["created_at"], kind, text))
        raised.append(alert)

    before = (previous or {}).get("band")
    after = air.get("band")
    if before in BANDS and after in BANDS and BANDS.index(after) > BANDS.index(before) and BANDS.index(after) >= 2:
        raise_alert("air", f"Air quality has worsened to {after}: India AQI {air['india_aqi']}, PM2.5 {air['pm25']:g}.")

    if weather:
        soon = weather["hours"][:3]
        chance = max((hour["rain_chance"] or 0) for hour in soon) if soon else 0
        dry_now = not (weather["now"].get("rain_mm") or 0)
        recent = connection.execute(
            "SELECT 1 FROM weather_alerts WHERE kind = 'rain' AND created_at >= ?", ((now - timedelta(hours=RAIN_REPEAT_HOURS)).isoformat(),)).fetchone()
        if chance >= RAIN_CHANCE and dry_now and not recent:
            raise_alert("rain", f"Rain is likely in the next few hours: a {chance}% chance.")
    return raised


def _recent_alerts(connection: sqlite3.Connection, now: datetime) -> list[dict]:
    rows = connection.execute(
        "SELECT id, created_at, kind, text FROM weather_alerts WHERE created_at >= ? ORDER BY created_at", ((now - timedelta(hours=24)).isoformat(),)).fetchall()
    return [{"id": row[0], "created_at": row[1], "kind": row[2], "text": row[3]} for row in rows]


async def refresh(connect, *, client_factory=egress.client, now=_utcnow) -> dict:
    moment = now()
    with connect() as connection:
        current = settings(connection)
        last = vault.get(connection, "weather.latest", None)
    apply_egress(current)
    statuses: dict[str, dict] = {}
    weather = None
    async with client_factory(timeout=httpx.Timeout(30.0, read=60.0)) as client:
        try:
            weather = await sources.forecast(client, _place(current, None))
            statuses["forecast"] = {"status": "ok"}
        except sources.SourceError as exc:
            statuses["forecast"] = {"status": "failed", "detail": str(exc)}
        humidity = (weather or (last or {}).get("weather") or {}).get("now", {}).get("humidity")
        place = _place(current, humidity)
        results = await asyncio.gather(*(_run_source(name, function, client, place) for name, function in sources.AIR_SOURCES.items()))

    readings: list[Reading] = []
    for name, found, status in results:
        statuses[name] = status
        readings.extend(found)
    air = combine(readings, moment)

    with connect() as connection:
        if air["used"]:
            air["flags"] = air["flags"] + _history_flags(connection, readings, air, moment)
        stamp = moment.isoformat()
        connection.executemany(
            "INSERT INTO air_readings (fetched_at, source, label, controller, pm25, at, distance_km) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(stamp, r.source, r.label, r.controller, r.pm25, r.at, r.distance_km) for r in readings],
        )
        connection.execute("DELETE FROM air_readings WHERE fetched_at < ?", ((moment - timedelta(days=30)).isoformat(),))
        previous_air = (last or {}).get("air") if (last or {}).get("air", {}).get("pm25") is not None else None
        new_alerts = _alerts(connection, previous_air, air, weather, moment) if air["used"] or weather else []

        good_air = air["used"] > 0
        result = {
            "at": stamp,
            "place": current["name"],
            "air": air if good_air else ((last or {}).get("air") or air),
            "air_at": stamp if good_air else (last or {}).get("air_at"),
            "air_is_old": not good_air and bool((last or {}).get("air_at")),
            "weather": weather or (last or {}).get("weather"),
            "weather_is_old": weather is None and bool((last or {}).get("weather")),
            "sources": statuses,
            "alerts": _recent_alerts(connection, moment),
        }
        vault.put(connection, "weather.latest", result)
    return {**result, "new_alerts": new_alerts}


def latest(connection: sqlite3.Connection, now=_utcnow) -> dict:
    cached = vault.get(connection, "weather.latest", None)
    if not cached:
        return {"at": None, "place": settings(connection)["name"], "air": combine([], now()), "air_at": None, "air_is_old": False,
                "weather": None, "weather_is_old": False, "sources": {}, "alerts": [], "age_minutes": None}
    age = None
    if cached.get("air_at"):
        age = int((now() - datetime.fromisoformat(cached["air_at"])).total_seconds() // 60)
    return {**cached, "age_minutes": age}


# ---------------------------------------------------------------- map

async def field(connect, *, client_factory=egress.client, now=_utcnow) -> dict:
    moment = now()
    with connect() as connection:
        cached = vault.get(connection, "weather.field", None)
        current = settings(connection)
    if cached and moment - datetime.fromisoformat(cached["fetched"]) < timedelta(minutes=FIELD_MINUTES) and cached.get("place") == [current["lat"], current["lon"]]:
        return cached["data"]
    apply_egress(current)
    try:
        async with client_factory(timeout=30.0) as client:
            data = await sources.grid(client, _place(current, None))
    except sources.SourceError as exc:
        if cached:
            return cached["data"]
        raise WeatherUnavailable(str(exc)) from exc
    with connect() as connection:
        vault.put(connection, "weather.field", {"fetched": moment.isoformat(), "place": [current["lat"], current["lon"]], "data": data})
    return data


async def satellite(connect, layer: str, *, client_factory=egress.client, now=_utcnow) -> dict:
    if layer not in LAYERS:
        raise ValueError("Unknown layer")
    candidates, mime, extension = LAYERS[layer]
    with connect() as connection:
        current = settings(connection)
    _, _, bbox = sources.grid_points(_place(current, None))
    box = ",".join(f"{value:.1f}" for value in bbox)
    folder = paths.subdir("weather")
    # Yesterday first, then the day before: today's pass may not be processed yet.
    days = [(now() - timedelta(days=offset)).date().isoformat() for offset in (1, 2)]
    tag = hashlib.sha256(f"{layer}{box}".encode()).hexdigest()[:12]
    for day in days:
        cached = sorted(folder.glob(f"{layer}-{day}-{tag}-*.{extension}"))
        if cached:
            return _image(layer, cached[0], mime, bbox, day)

    apply_egress(current)
    problem = "NASA had no usable picture for the last two days."
    async with client_factory(timeout=60.0) as client:
        for day in days:
            for name in candidates:
                params = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": name, "STYLES": "", "CRS": "EPSG:4326",
                          "BBOX": box, "WIDTH": "768", "HEIGHT": "768", "FORMAT": mime, "TIME": day}
                if extension == "png":
                    params["TRANSPARENT"] = "TRUE"
                try:
                    response = await client.get(GIBS + "?" + "&".join(f"{key}={value}" for key, value in params.items()))
                    response.raise_for_status()
                except (httpx.HTTPError, egress.EgressBlocked) as exc:
                    problem = f"NASA imagery is unavailable: {exc}"
                    continue
                if not response.headers.get("content-type", "").startswith("image/") or len(response.content) > 8_000_000:
                    problem = "NASA sent something other than an image."
                    continue
                if extension == "jpg" and len(response.content) < BLANK_JPEG_BYTES:
                    continue
                file = folder / f"{layer}-{day}-{tag}-{name}.{extension}"
                file.write_bytes(response.content)
                return _image(layer, file, mime, bbox, day)
    raise WeatherUnavailable(problem)


def _image(layer: str, file, mime: str, bbox: list, day: str) -> dict:
    name = file.stem.split("-")[-1]
    satellite_name = next((words for prefix, words in LAYER_WORDS.items() if name.startswith(prefix)), name)
    data = base64.b64encode(file.read_bytes()).decode("ascii")
    return {"layer": layer, "date": day, "bbox": bbox, "source": satellite_name, "image": f"data:{mime};base64,{data}"}


# ---------------------------------------------------------------- words

AGREEMENT_WORDS = {"agree": "the sources agree", "disagree": "the sources disagree", "single": "from one source only"}


def briefing_line(connection: sqlite3.Connection) -> str | None:
    cached = vault.get(connection, "weather.latest", None)
    if not cached:
        return None
    lines = []
    air = cached.get("air") or {}
    if air.get("pm25") is not None:
        old = " (an old reading)" if cached.get("air_is_old") else ""
        lines.append(f"Air: {air['band']}, India AQI {air['india_aqi']}, PM2.5 {air['pm25']:g}, {AGREEMENT_WORDS.get(air['agreement'], '')}{old}.")
    weather = cached.get("weather")
    if weather:
        now = weather["now"]
        chance = max((hour.get("rain_chance") or 0) for hour in weather["hours"]) if weather["hours"] else 0
        lines.append(f"Weather: {now['temperature']:.0f}°C, feels like {now['feels_like']:.0f}°C. Rain chance up to {chance}% in the next 24 hours.")
    return "\n".join(lines) or None


async def loop(connect, on_alert, minutes: int = 30) -> None:
    """Refresh in the background. Never stops on an error."""
    import logging

    await asyncio.sleep(5)
    while True:
        try:
            result = await refresh(connect)
            for alert in result["new_alerts"]:
                on_alert(alert)
        except Exception:
            logging.exception("Weather refresh failed")
        await asyncio.sleep(minutes * 60)
