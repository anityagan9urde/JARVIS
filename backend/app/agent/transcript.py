"""A full record of every session, with payloads sealed at rest."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from .. import vault


def setup(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS agent_sessions (
            seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, parent_id TEXT, kind TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS agent_events (
            id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, kind TEXT NOT NULL, blob BLOB NOT NULL, created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS agent_events_session ON agent_events (session_id, id);
        """
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def start(connection: sqlite3.Connection, parent_id: str | None = None, kind: str = "main") -> str:
    session_id = uuid.uuid4().hex
    connection.execute(
        "INSERT INTO agent_sessions (id, parent_id, kind, created_at) VALUES (?, ?, ?, ?)", (session_id, parent_id, kind, _now())
    )
    return session_id


def exists(connection: sqlite3.Connection, session_id: str) -> bool:
    return connection.execute("SELECT 1 FROM agent_sessions WHERE id = ?", (session_id,)).fetchone() is not None


def append(connection: sqlite3.Connection, session_id: str, kind: str, payload: dict) -> int:
    if not exists(connection, session_id):
        raise ValueError("Unknown session")
    blob = vault.seal(json.dumps(payload, default=str).encode(), session_id.encode())
    cursor = connection.execute(
        "INSERT INTO agent_events (session_id, kind, blob, created_at) VALUES (?, ?, ?, ?)", (session_id, kind, blob, _now())
    )
    return cursor.lastrowid


def events(connection: sqlite3.Connection, session_id: str, after: int = 0) -> list[dict]:
    found = connection.execute(
        "SELECT id, kind, blob, created_at FROM agent_events WHERE session_id = ? AND id > ? ORDER BY id", (session_id, after)
    ).fetchall()
    return [
        {"id": row[0], "kind": row[1], "payload": json.loads(vault.unseal(row[2], session_id.encode())), "created_at": row[3]}
        for row in found
    ]


def sessions(connection: sqlite3.Connection, limit: int = 20) -> list[dict]:
    found = connection.execute(
        "SELECT id, parent_id, kind, created_at FROM agent_sessions ORDER BY seq DESC LIMIT ?", (max(1, limit),)
    ).fetchall()
    return [{"id": row[0], "parent_id": row[1], "kind": row[2], "created_at": row[3]} for row in found]
