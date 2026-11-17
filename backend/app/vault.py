"""Encryption at rest for sensitive values.

AES-256-GCM with a key held in the Windows credential store. Only sealed
bytes reach the database file.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import sqlite3
from datetime import datetime, timezone

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = b"v1"
NONCE_BYTES = 12
SERVICE = "JARVIS"
KEY_NAME = "vault-key"


class VaultError(Exception):
    pass


def _decode_key(text: str) -> bytes:
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VaultError("Vault key is not valid base64") from exc
    if len(raw) != 32:
        raise VaultError("Vault key must be 32 bytes")
    return raw


def key() -> bytes:
    override = os.environ.get("JARVIS_VAULT_KEY")
    if override:
        return _decode_key(override)
    try:
        import keyring

        stored = keyring.get_password(SERVICE, KEY_NAME)
        if stored is None:
            stored = base64.b64encode(os.urandom(32)).decode()
            keyring.set_password(SERVICE, KEY_NAME, stored)
    except VaultError:
        raise
    except Exception as exc:
        raise VaultError(f"Credential store unavailable: {exc}") from exc
    return _decode_key(stored)


def seal(plaintext: bytes, aad: bytes = b"") -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    return PREFIX + nonce + AESGCM(key()).encrypt(nonce, plaintext, aad)


def unseal(blob: bytes, aad: bytes = b"") -> bytes:
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < len(PREFIX) + NONCE_BYTES + 16 or not bytes(blob).startswith(PREFIX):
        raise VaultError("Not a sealed value")
    data = bytes(blob)
    nonce = data[len(PREFIX):len(PREFIX) + NONCE_BYTES]
    try:
        return AESGCM(key()).decrypt(nonce, data[len(PREFIX) + NONCE_BYTES:], aad)
    except InvalidTag as exc:
        raise VaultError("Sealed value failed verification") from exc


def setup(connection: sqlite3.Connection) -> None:
    connection.execute(
        "CREATE TABLE IF NOT EXISTS secure_kv (name TEXT PRIMARY KEY, blob BLOB NOT NULL, updated_at TEXT NOT NULL)"
    )


def put(connection: sqlite3.Connection, name: str, value) -> None:
    blob = seal(json.dumps(value).encode(), name.encode())
    connection.execute(
        "INSERT INTO secure_kv (name, blob, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET blob = excluded.blob, updated_at = excluded.updated_at",
        (name, blob, datetime.now(timezone.utc).isoformat()),
    )


def get(connection: sqlite3.Connection, name: str, default=None):
    row = connection.execute("SELECT blob FROM secure_kv WHERE name = ?", (name,)).fetchone()
    if row is None:
        return default
    return json.loads(unseal(row[0], name.encode()))
