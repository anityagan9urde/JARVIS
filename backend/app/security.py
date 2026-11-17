"""Worker authentication and a small report on the security posture."""
from __future__ import annotations

import hmac
import os
from urllib.parse import urlsplit

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def require_token() -> str:
    token = os.environ.get("JARVIS_AUTH_TOKEN") or ""
    if not token:
        raise RuntimeError("JARVIS_AUTH_TOKEN is required")
    return token


def token_ok(presented: str | None) -> bool:
    expected = os.environ.get("JARVIS_AUTH_TOKEN") or ""
    if not expected or not presented:
        return False
    return hmac.compare_digest(presented.encode(), expected.encode())


def _host(value: str) -> str:
    text = value.strip()
    if "//" not in text:
        text = "//" + text
    try:
        return (urlsplit(text).hostname or "").lower()
    except ValueError:
        return ""


def ollama_loopback() -> bool:
    for name in ("JARVIS_OLLAMA_URL", "OLLAMA_HOST"):
        value = os.environ.get(name)
        if value and _host(value) not in LOOPBACK:
            return False
    return True


def _ollama_port() -> int:
    value = os.environ.get("JARVIS_OLLAMA_URL") or "http://127.0.0.1:11434"
    try:
        return urlsplit(value if "//" in value else "//" + value).port or 11434
    except ValueError:
        return 11434


def _tcp_sockets():
    import psutil

    return psutil.net_connections(kind="tcp")


def _is_listener(connection) -> bool:
    # Windows reports some bound, listening sockets with status NONE and no remote end.
    if connection.status == "LISTEN":
        return True
    return connection.status == "NONE" and not getattr(connection, "raddr", None)


def ollama_listening(sockets=_tcp_sockets) -> list[str]:
    """Addresses the Ollama port is actually listening on, read from the system."""
    port = _ollama_port()
    try:
        found = sockets()
    except Exception:
        return []
    addresses = {
        connection.laddr.ip
        for connection in found
        if _is_listener(connection) and connection.laddr and connection.laddr.port == port
    }
    return sorted(addresses)


def status(sockets=_tcp_sockets) -> dict:
    from . import egress

    from .agent import hooks

    listening = ollama_listening(sockets)
    return {
        "token_required": True,
        "hooks_error": hooks.load().error,
        "ollama_loopback": ollama_loopback() and all(address in LOOPBACK for address in listening),
        "ollama_listening": listening,
        "egress_allowed_hosts": sorted(egress.ALLOWED_HOSTS),
        "egress_blocked_recent": list(egress.blocked_log)[-10:],
    }
