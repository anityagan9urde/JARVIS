"""One real refresh of every weather and air source, on a throwaway database.

Usage: .venv312\\Scripts\\python.exe scripts/live-weather-check.py
Add keys to try the keyed sources: set JARVIS_WAQI_KEY or JARVIS_OPENAQ_KEY first.
"""
import asyncio
import base64
import os
import sys
import tempfile
from pathlib import Path

temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["JARVIS_DATA_DIR"] = temp.name
os.environ["JARVIS_VAULT_KEY"] = base64.b64encode(os.urandom(32)).decode()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import main as worker  # noqa: E402
from app.weather import service  # noqa: E402


async def run() -> int:
    worker.setup_db()
    worker.setup_modules()
    keys = {name: os.environ.get(f"JARVIS_{name.upper()}_KEY", "") for name in ("waqi", "openaq")}
    if any(keys.values()):
        with worker.db_session() as connection:
            service.save_settings(connection, {"keys": keys})
    result = await service.refresh(worker.db_session)
    print("place:", result["place"])
    for name, status in result["sources"].items():
        print(f"  {name:17} {status['status']:8} {status.get('count', '')} {status.get('detail', '')[:90]}")
    air = result["air"]
    print(f"air: PM2.5 {air['pm25']}  India AQI {air['india_aqi']} ({air['band']})  US AQI {air['us_aqi']}  agreement {air['agreement']}  spread {air['spread']}")
    for group in air["groups"]:
        print(f"  {group['controller']:11} {group['pm25']:>6}  " + ", ".join(f"{s['label']} {s['pm25']}" for s in group["sources"]))
    for flag in air["flags"]:
        print("  flag:", flag["kind"], flag["detail"])
    weather = result["weather"]
    if weather:
        now = weather["now"]
        print(f"weather: {now['temperature']}C feels {now['feels_like']}C humidity {now['humidity']}% wind {now['wind']} km/h from {now['wind_from']}  hours {len(weather['hours'])}")
    field = await service.field(worker.db_session)
    print(f"field: {field['rows']}x{field['cols']} bbox {field['bbox']}  PM2.5 range {min(field['pm25']):.0f}-{max(field['pm25']):.0f}")
    for layer in ("true_colour", "aerosol"):
        image = await service.satellite(worker.db_session, layer)
        print(f"satellite {layer}: {image['date']} {len(image['image']) // 1024} KB")
    with worker.db_session() as connection:
        print("briefing:", worker.mission_output(connection, "briefing").splitlines()[-2:])
    ok = result["sources"]["cams"]["status"] == "ok" and weather is not None and air["pm25"] is not None
    print("WEATHER CHECK PASSED" if ok else "WEATHER CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
