"""Health tables, kept apart from everything else so they can be exported or wiped by themselves.

Numbers only: no pictures, no audio.
"""
from __future__ import annotations

import sqlite3
import uuid


def setup(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS health_readings (
            id TEXT PRIMARY KEY,
            metric TEXT NOT NULL,
            value REAL NOT NULL,
            at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS health_readings_at ON health_readings (metric, at);
        CREATE TABLE IF NOT EXISTS health_events (
            id TEXT PRIMARY KEY,
            check_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            text TEXT NOT NULL,
            at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS health_events_at ON health_events (check_name, at);
        """
    )


def reading(connection: sqlite3.Connection, metric: str, value: float, at: float) -> None:
    connection.execute("INSERT INTO health_readings (id, metric, value, at) VALUES (?, ?, ?, ?)",
                       (uuid.uuid4().hex, metric, float(value), at))


def event(connection: sqlite3.Connection, check: str, kind: str, text: str, at: float) -> str:
    event_id = uuid.uuid4().hex
    connection.execute("INSERT INTO health_events (id, check_name, kind, text, at) VALUES (?, ?, ?, ?, ?)",
                       (event_id, check, kind, text, at))
    return event_id


def last_nudges(connection: sqlite3.Connection) -> dict[str, float]:
    rows = connection.execute("SELECT check_name, MAX(at) FROM health_events WHERE kind = 'nudge' GROUP BY check_name").fetchall()
    return {row[0]: row[1] for row in rows}


def readings_since(connection: sqlite3.Connection, since: float) -> list[tuple[str, float, float]]:
    return [tuple(row) for row in connection.execute(
        "SELECT metric, value, at FROM health_readings WHERE at >= ? ORDER BY at", (since,)).fetchall()]


def events_since(connection: sqlite3.Connection, since: float) -> list[dict]:
    return [{"check": row[0], "kind": row[1], "text": row[2], "at": row[3]} for row in connection.execute(
        "SELECT check_name, kind, text, at FROM health_events WHERE at >= ? ORDER BY at", (since,)).fetchall()]


def wipe(connection: sqlite3.Connection) -> None:
    connection.execute("DELETE FROM health_readings")
    connection.execute("DELETE FROM health_events")
