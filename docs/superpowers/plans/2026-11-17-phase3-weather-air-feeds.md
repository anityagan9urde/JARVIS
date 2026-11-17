# Phase 3 Weather, Air and Area Feeds Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Weather and air for Mulund from several independent sources combined into one honest number, a wind and air map, alerts, and a wall of public camera feeds.

**Architecture:** A `backend/app/weather/` package. Pure modules hold the maths (AQI scales, humidity correction, consensus) and are tested without a network. Each source is one async function behind the outbound gateway, tested with a mock transport. A service polls in the background, stores every reading, raises alerts, and serves the interface. Feeds live in `backend/app/feeds.py` with a guard that refuses private and loopback addresses.

**Tech Stack:** Python 3.12, httpx through `app.egress`, SQLite, React, Canvas 2D.

**Spec:** `docs/superpowers/specs/2026-11-16-jarvis-living-agent-design.md`, sections 9 (weather and air) and 10 (area feeds).

## Findings that shaped this plan (checked 2026-11-17)

| Source | Controlled by | Key | Near Mulund |
|---|---|---|---|
| Open-Meteo air quality (CAMS) | European Copernicus programme | none | works, also as a grid |
| Open-Meteo forecast | Open-Meteo | none | works |
| WAQI | government stations (MPCB, CPCB) plus some community sensors | free token | Mulund West station exists |
| OpenAQ | government stations | free key | not checked without a key |
| Sensor.Community | citizens | none | **no sensors within 40 km** |
| AirGradient public map | citizens | none | **no sensors within 40 km** |
| NASA GIBS | NASA | none | true colour and aerosol layers work |

Without keys the consensus has one live source. The plan builds every source anyway, so the consensus grows as keys are added or sensors appear, and adds the owner's own sensor as a first-class source. AirGradient monitors are open-source hardware with a local network endpoint, which makes them a good fit for that sensor.

## Global Constraints

- Every request goes through `app.egress`. The weather hosts are allowed as one named group at startup. WAQI and OpenAQ hosts are allowed only when their key is set.
- Coordinates sent to any service are rounded to one decimal place, about 10 km. The AirGradient map is downloaded whole and filtered locally, so it receives no location.
- Keys are stored with `app.vault` and never returned to the interface.
- Readings are compared as PM2.5 in micrograms per cubic metre. Index values are computed only for display, on both the Indian and the US scale.
- Feed URLs must resolve only to public addresses, at add time and at every fetch, including each redirect.
- Tests never touch the network. Background fetching is off when `JARVIS_BACKGROUND_FETCH=0`.

## Review Focus

1. **A WAQI value is an index, not a concentration.** It must be converted back to PM2.5 before comparison. Test in Task 1.
2. **Every source fails at once** (no network). The weather view says so and keeps the last good reading with its age. Tests in Tasks 3 and 4.
3. **A feed URL that points at this machine or the home network**, directly, by DNS, or through a redirect. Refused. Tests in Task 6.
4. **One source far off the others.** It is flagged and cannot drag the headline. Test in Task 2.
5. **A station that stops changing or goes quiet during bad air.** Flagged. Test in Task 4.

---

### Task 1: AQI scales and humidity correction

**Files:** `backend/app/weather/aqi.py`, `tests/test_weather_aqi.py`

**Produces:** `india_aqi(pm25) -> int` (CPCB breakpoints), `us_aqi(pm25) -> int` (EPA 2024 breakpoints), `pm25_from_us_aqi(aqi) -> float`, `india_band(aqi) -> str` (good, satisfactory, moderate, poor, very poor, severe), `dry_pm25(pm25, humidity_percent, kappa=0.62) -> float` (Crilley 2018 hygroscopic growth correction, humidity capped at 95).

- [x] Tests at every breakpoint edge, inverse round trip, band names, correction is identity at low humidity and shrinks readings at high humidity, invalid inputs raise `ValueError`.
- [x] Fail, implement, pass, commit.

### Task 2: Consensus

**Files:** `backend/app/weather/consensus.py`, `tests/test_weather_consensus.py`

**Produces:** `Reading(source, label, controller, pm25, at, distance_km=None, note="")`; `combine(readings, now, stale_after_hours=3) -> dict` with `pm25`, `india_aqi`, `us_aqi`, `band`, `spread` (low, high), `agreement` ("agree", "disagree", "single", "none"), `groups` (controller, pm25, sources), `flags` (source, kind, detail), `used`, `stale`.

Rules: stale readings are listed, not used. Each controller's readings collapse to their median, so several government stations are one voice. The headline is a weighted median of the groups: own sensor 3, every other group 1. A group more than the larger of 15 micrograms or 40 percent away from the median of the others is flagged high or low.

- [x] Tests: single source; agreement; one government outlier flagged and the headline unmoved; several stations count once; own sensor outweighs; stale excluded; nothing usable gives `agreement` "none".
- [x] Fail, implement, pass, commit.

### Task 3: Sources

**Files:** `backend/app/weather/sources.py`, `tests/test_weather_sources.py`

**Produces:** async functions, each taking a client and settings and returning readings or raising `SourceError`: `open_meteo_air`, `sensor_community`, `airgradient_public`, `waqi`, `openaq`, `own_sensor`; plus `forecast(client, lat, lon) -> dict` and `grid(client, bbox, rows, cols) -> dict`.

- [x] Tests with mock transports for each, using real response shapes recorded today; WAQI index converted; citizen and own readings humidity corrected; keyed sources raise `SourceError("no key")` without a key; coordinates in every outgoing URL are rounded.
- [x] Fail, implement, pass, commit.

### Task 4: The weather service

**Files:** `backend/app/weather/service.py`, `backend/app/main.py`, `tests/test_weather_service.py`

**Produces:** settings in the vault (place name, latitude, longitude, keys, own sensor address); table `air_readings`; `refresh() -> dict` running every source, storing readings, computing the consensus, adding flatline and silent-station flags from history, and raising alerts; endpoints `GET /weather`, `POST /weather/refresh`, `GET /weather/settings`, `POST /weather/settings`, `GET /weather/field`, `GET /weather/satellite`. A background loop refreshes every 30 minutes. The briefing gains a weather and air line.

- [x] Tests: settings round trip without exposing keys; refresh stores readings and survives every source failing; last good reading served with its age; flatline flag after four identical station readings; silent station flag during poor air; alert raised once when the band worsens and once for rain; field and satellite served from cache; briefing line.
- [x] Fail, implement, pass, commit.

### Task 5: Agent tool and views

**Files:** `backend/app/agent/builtin.py`, `src/commands.ts`, `src/views/Weather.tsx`, `src/views/AirMap.tsx`, `src/views/index.tsx`, `src/types.ts`, `src/api.ts`, styles.

**Produces:** tool `get_weather(what)` with `now`, `forecast`, `air_quality`; views `weather` and `feeds` added to the `show` tool and to the interface. The weather view: the headline on both scales, how far the sources agree, each source with its own reading, flags, the next 24 hours, and the settings for place, keys and own sensor. The map: satellite image, PM2.5 colour layer, wind particles, home marked.

- [x] Tests: tool answers from cached data; frontend test for the map's interpolation and particle step.
- [x] Fail, implement, pass, commit.

### Task 6: Area feeds

**Files:** `backend/app/netguard.py`, `backend/app/feeds.py`, `backend/app/main.py`, `src/views/Feeds.tsx`, `tests/test_feeds.py`

**Produces:** `netguard.public_only(host)` resolves and refuses loopback, private, link-local, carrier-grade, multicast and reserved addresses; feeds stored in the vault; `POST /feeds`, `DELETE /feeds/{id}`, `GET /feeds`, `GET /feeds/{id}/snapshot` (image only, at most 4 MB, redirects checked hop by hop, at most 3).

- [x] Tests: private, loopback and IPv6 local addresses refused; a public name resolving to a private address refused; a redirect to a private address refused; non-image refused; oversize refused; deleting the last feed for a host removes it from the allowlist.
- [x] Fail, implement, pass, commit.

### Task 7: Look at it, then ship

- [x] Screenshots of the weather view, the map and the feeds view in the real app. Fix what is wrong.
- [x] One live refresh against the real services. Record what each source returned.
- [x] Every check. Commit, push, open the pull request.

## Out of scope

- The whole-Earth globe. The map covers the Mumbai region, which is where the decisions are.
- Weighting sources by their track record against the owner's sensor. That needs weeks of paired readings and belongs to phase 7.
- Health nudges from air quality. They belong to the health module in phase 5, which will read the consensus from this service.
- Windy webcams. They need a key the owner does not have yet, and public stream links cover the first version.
