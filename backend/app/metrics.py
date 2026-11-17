"""A local metrics log: one row per measurement."""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone


def setup(connection: sqlite3.Connection) -> None:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS metrics ("
        "id INTEGER PRIMARY KEY, ts TEXT NOT NULL, name TEXT NOT NULL, value REAL NOT NULL, tags TEXT NOT NULL DEFAULT '{}')"
    )
    connection.execute("CREATE INDEX IF NOT EXISTS metrics_name_ts ON metrics (name, ts)")


def record(connection: sqlite3.Connection, name: str, value: float, **tags) -> None:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Metric {name} is not a finite number")
    connection.execute(
        "INSERT INTO metrics (ts, name, value, tags) VALUES (?, ?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(), name, number, json.dumps(tags, sort_keys=True)),
    )


def series(connection: sqlite3.Connection, name: str, since: str | None = None, limit: int = 500) -> list[dict]:
    query = "SELECT ts, value, tags FROM metrics WHERE name = ?"
    args: list = [name]
    if since:
        query += " AND ts >= ?"
        args.append(since)
    query += " ORDER BY id DESC LIMIT ?"
    args.append(max(1, int(limit)))
    found = connection.execute(query, args).fetchall()
    return [{"ts": row[0], "value": row[1], "tags": json.loads(row[2])} for row in reversed(found)]


def prune(connection: sqlite3.Connection, keep_days: int = 30) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat()
    return connection.execute("DELETE FROM metrics WHERE ts < ?", (cutoff,)).rowcount
