"""What JARVIS says when the owner comes home. Short enough to hear in one breath."""
from __future__ import annotations

from datetime import datetime


def _part_of_day(moment: datetime) -> str:
    hour = moment.hour
    if 5 <= hour < 12:
        return "Good morning."
    if 12 <= hour < 17:
        return "Good afternoon."
    if 17 <= hour < 23:
        return "Good evening."
    return "Welcome back."


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 60:
        return _plural(max(1, minutes), "minute")
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return _plural(hours, "hour") + (" " + _plural(minutes, "minute") if minutes else "")
    days, hours = divmod(hours, 24)
    return _plural(days, "day") + (" " + _plural(hours, "hour") if hours and days < 3 else "")


def compose(now: datetime, away_seconds: float | None, tasks: list[str], next_mission: str | None, air: dict | None) -> str:
    parts = [_part_of_day(now)]
    if away_seconds is None:
        parts.append("I'll greet you like this whenever you come back after a while.")
    else:
        parts.append(f"You were away for {duration(away_seconds)}.")
    if tasks:
        parts.append(f"You have {_plural(len(tasks), 'open task')}. First up: {tasks[0]}.")
    if next_mission:
        parts.append(f"Next: {next_mission}.")
    if air and air.get("pm25") is not None:
        parts.append(f"The air is {air['band']}, AQI {air['india_aqi']}.")
    return " ".join(parts)
