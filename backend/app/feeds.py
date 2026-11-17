"""Public camera feeds the owner adds by link. Snapshots only, fetched through the gateway.

Every address is checked at add time and again at each fetch and each redirect,
so a feed can never be used to reach this machine or the home network.
"""
from __future__ import annotations

import asyncio
import base64
import sqlite3
import uuid
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import httpx

from . import egress, netguard, vault

MAX_FEEDS = 40
MAX_BYTES = 4_000_000
MAX_REDIRECTS = 3
KEY = "feeds"


class FeedError(Exception):
    pass


def listing(connection: sqlite3.Connection) -> list[dict]:
    return vault.get(connection, KEY, []) or []


def _check_url(url: str, field: str) -> urlsplit:
    text = (url or "").strip()
    if len(text) > 2000:
        raise ValueError(f"The {field} is too long.")
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise ValueError(f"The {field} is not a valid link.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"The {field} must be an http or https link.")
    if parts.username or parts.password:
        raise ValueError(f"The {field} must not contain a user name or password.")
    return parts


def add(connection: sqlite3.Connection, name: str, url: str, page: str | None = None, resolver=netguard._resolve) -> dict:
    title = (name or "").strip()
    if not title or len(title) > 80:
        raise ValueError("Give the feed a name of 1 to 80 characters.")
    parts = _check_url(url, "image link")
    if page:
        _check_url(page, "page link")
    try:
        netguard.public_only(parts.hostname, resolver=resolver)
    except netguard.Refused as exc:
        raise ValueError(f"That camera cannot be added: {exc}.") from exc
    current = listing(connection)
    if len(current) >= MAX_FEEDS:
        raise ValueError(f"There can be at most {MAX_FEEDS} feeds.")
    feed = {"id": uuid.uuid4().hex[:12], "name": title, "url": url.strip(), "page": (page or "").strip() or None,
            "host": parts.hostname.lower(), "added": datetime.now(timezone.utc).isoformat()}
    vault.put(connection, KEY, [*current, feed])
    egress.allow(feed["host"])
    return feed


def remove(connection: sqlite3.Connection, feed_id: str) -> bool:
    current = listing(connection)
    kept = [feed for feed in current if feed["id"] != feed_id]
    if len(kept) == len(current):
        return False
    vault.put(connection, KEY, kept)
    gone = {feed["host"] for feed in current} - {feed["host"] for feed in kept}
    for host in gone:
        egress.ALLOWED_HOSTS.discard(host)
    return True


def apply_egress(connection: sqlite3.Connection) -> None:
    for feed in listing(connection):
        egress.allow(feed["host"])


async def snapshot(feed: dict, *, client_factory=egress.client, resolver=netguard._resolve) -> dict:
    url = feed["url"]
    async with client_factory(timeout=20.0, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            host = (urlsplit(url).hostname or "").lower()
            if host != feed["host"]:
                raise FeedError("The camera sent us to a different site, so the picture was not fetched.")
            try:
                await asyncio.to_thread(netguard.public_only, host, resolver)
            except netguard.Refused as exc:
                raise FeedError(f"Refused: {exc}.") from exc
            try:
                async with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers.get("location", ""))
                        continue
                    if response.status_code != 200:
                        raise FeedError(f"The camera answered {response.status_code}.")
                    kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if not kind.startswith("image/"):
                        raise FeedError("The link did not return a picture.")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise FeedError("The picture is too large.")
            except (httpx.HTTPError, egress.EgressBlocked) as exc:
                raise FeedError(f"The camera is unreachable: {exc}") from exc
            return {"image": f"data:{kind};base64,{base64.b64encode(bytes(body)).decode('ascii')}", "at": datetime.now(timezone.utc).isoformat()}
    raise FeedError("The camera redirected too many times.")
