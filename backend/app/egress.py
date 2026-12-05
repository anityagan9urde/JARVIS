"""The only place the worker builds HTTP clients.

Every request is checked against an allowlist before a connection is made,
including each hop of a redirect. Loopback is always allowed. Other hosts
must be added by name with allow().
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
ALLOWED_HOSTS: set[str] = set()
blocked_log: deque[tuple[str, str]] = deque(maxlen=100)


class EgressBlocked(Exception):
    def __init__(self, host: str):
        super().__init__(f"Outbound request to {host or 'an invalid address'} is not allowed")
        self.host = host


def allow(host: str) -> None:
    name = host.strip().lower()
    if not name or "/" in name or ":" in name:
        raise ValueError("allow() takes a bare host name")
    ALLOWED_HOSTS.add(name)


def _host(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https"):
        return ""
    return (parts.hostname or "").lower()


def is_allowed(url: str) -> bool:
    host = _host(str(url))
    return bool(host) and (host in LOOPBACK or host in ALLOWED_HOSTS)


async def _guard(request: httpx.Request) -> None:
    url = str(request.url)
    if not is_allowed(url):
        host = _host(url)
        blocked_log.append((datetime.now(timezone.utc).isoformat(), host))
        raise EgressBlocked(host)


def client(**kwargs) -> httpx.AsyncClient:
    hooks = kwargs.pop("event_hooks", None) or {}
    request_hooks = [_guard, *hooks.get("request", [])]
    kwargs.setdefault("trust_env", False)
    return httpx.AsyncClient(event_hooks={**hooks, "request": request_hooks}, **kwargs)


def _guard_sync(request: httpx.Request) -> None:
    url = str(request.url)
    if not is_allowed(url):
        host = _host(url)
        blocked_log.append((datetime.now(timezone.utc).isoformat(), host))
        raise EgressBlocked(host)


def sync_client(**kwargs) -> httpx.Client:
    """The same allowlist for code that runs in a worker thread."""
    hooks = kwargs.pop("event_hooks", None) or {}
    request_hooks = [_guard_sync, *hooks.get("request", [])]
    kwargs.setdefault("trust_env", False)
    return httpx.Client(event_hooks={**hooks, "request": request_hooks}, **kwargs)


def guard_requests() -> None:
    """Apply the same allowlist to the requests library, which Spotify's client uses.

    A blocked request raises an error that is both a requests ConnectionError, so
    libraries treat it as a network failure, and an EgressBlocked, so it can be told apart.
    """
    import requests
    import requests.adapters

    adapter = requests.adapters.HTTPAdapter
    if getattr(adapter.send, "_jarvis_guard", False):
        return

    class RequestsBlocked(requests.exceptions.ConnectionError, EgressBlocked):
        def __init__(self, host: str):
            EgressBlocked.__init__(self, host)

    original = adapter.send

    def send(self, request, *args, **kwargs):
        if not is_allowed(request.url):
            host = _host(request.url)
            blocked_log.append((datetime.now(timezone.utc).isoformat(), host))
            raise RequestsBlocked(host)
        return original(self, request, *args, **kwargs)

    send._jarvis_guard = True
    send.__wrapped__ = original
    adapter.send = send
