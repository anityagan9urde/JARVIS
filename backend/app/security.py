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


def status() -> dict:
    from . import egress

    return {
        "token_required": True,
        "ollama_loopback": ollama_loopback(),
        "egress_allowed_hosts": sorted(egress.ALLOWED_HOSTS),
        "egress_blocked_recent": list(egress.blocked_log)[-10:],
    }
