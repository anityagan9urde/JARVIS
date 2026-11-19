"""Plain Spotify playback, with or without mood music: search, playlists, play, pause, skip, volume.

It uses the same Spotify login and app as mood music. Calls go through Mood Music's Spotify service,
which turns Spotify's errors into plain ones, and through the outbound gateway, which allows only
Spotify's own addresses. Album art is fetched here and handed to the window as a data address,
because the window itself loads nothing from the internet.
"""
from __future__ import annotations

import base64
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from .. import egress

SPOTIFY_HOSTS = ("api.spotify.com", "accounts.spotify.com")
ART_HOST = "i.scdn.co"
ART_KEEP = 120
KINDS = ("track", "playlist", "album", "artist")


class PlayerError(Exception):
    pass


def _default_service(client_id: str):
    from moodmusic.spotify.client import SpotifyService, make_spotify

    # The window waits on these calls, so a rate limit is reported rather than slept through.
    return SpotifyService(make_spotify(client_id), retry_429=False)


def _default_client_id(folder: Path) -> str | None:
    from moodmusic.config import load_settings

    return load_settings(folder / "settings.json").spotify_client_id or None


def _default_fetch(url: str) -> tuple[bytes, str]:
    egress.allow(ART_HOST)
    with egress.sync_client(timeout=6.0) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.content, response.headers.get("Content-Type", "image/jpeg")


def _artists(item: dict) -> str:
    return ", ".join(artist.get("name", "") for artist in item.get("artists") or [] if artist)


def _image(images: list | None, smallest: bool = False) -> str | None:
    images = [image for image in images or [] if image and image.get("url")]
    if not images:
        return None
    # Spotify lists the largest first.
    return images[-1]["url"] if smallest else images[min(1, len(images) - 1)]["url"]


def kind_of(uri: str) -> str:
    parts = uri.split(":")
    if len(parts) < 3 or parts[0] != "spotify" or parts[1] not in KINDS or not parts[2]:
        raise PlayerError("That is not something Spotify can play.")
    return parts[1]


class Player:
    def __init__(self, folder: Path, service_factory: Callable | None = None, client_id: Callable[[], str | None] | None = None,
                 fetch: Callable[[str], tuple[bytes, str]] | None = None):
        self.folder = Path(folder)
        self.service_factory = service_factory or _default_service
        self.client_id = client_id or (lambda: _default_client_id(self.folder))
        self.fetch = fetch or _default_fetch
        self.used = False
        self._service = None
        self._lock = threading.Lock()
        self._art: OrderedDict[str, str] = OrderedDict()
        self._art_lock = threading.Lock()

    # ---------------------------------------------------------------- the connection

    def reset(self) -> None:
        """Forget the client, after a new login."""
        with self._lock:
            self._service = None

    def _need(self):
        from moodmusic.spotify.client import SpotifyError

        with self._lock:
            self.used = True
            for host in SPOTIFY_HOSTS:
                egress.allow(host)
            egress.guard_requests()
            if self._service is None:
                client_id = self.client_id()
                if not client_id:
                    raise PlayerError("No Spotify app is set up yet. Set it up once in the Mood Music app.")
                try:
                    self._service = self.service_factory(client_id)
                except SpotifyError as exc:
                    raise PlayerError(str(exc)) from exc
            return self._service

    def _call(self, name: str, *args, **kwargs):
        from moodmusic.spotify.client import AuthRequired, NoActiveDevice, NotPremium, RateLimited, SpotifyError

        service = self._need()
        try:
            return service._call(getattr(service.sp, name), *args, **kwargs)
        except AuthRequired as exc:
            raise PlayerError("Log in to Spotify first.") from exc
        except NoActiveDevice as exc:
            raise PlayerError("Spotify is not open anywhere. Open Spotify on this computer or your phone, then try again.") from exc
        except NotPremium as exc:
            raise PlayerError("Playing from here needs Spotify Premium.") from exc
        except RateLimited as exc:
            raise PlayerError("Spotify asked us to slow down. Try again in a minute.") from exc
        except SpotifyError as exc:
            if "HTTP 403" in str(exc):
                raise PlayerError("Spotify would not do that right now. It may already be done, or this song does not allow it.") from exc
            raise PlayerError(str(exc)) from exc

    # ---------------------------------------------------------------- art

    def art(self, url: str | None) -> str | None:
        """An image as a data address, kept for the most recent few. None when it cannot be fetched."""
        if not url or not url.startswith("https://" + ART_HOST + "/"):
            return None
        with self._art_lock:
            if url in self._art:
                self._art.move_to_end(url)
                return self._art[url]
        try:
            data, kind = self.fetch(url)
        except Exception:
            return None
        if not kind.startswith("image/"):
            return None
        address = f"data:{kind};base64,{base64.b64encode(data).decode()}"
        with self._art_lock:
            self._art[url] = address
            while len(self._art) > ART_KEEP:
                self._art.popitem(last=False)
        return address

    # ---------------------------------------------------------------- reading

    def now(self) -> dict | None:
        reply = self._call("current_playback")
        if not reply:
            return None
        item = reply.get("item") or {}
        device = reply.get("device") or {}
        context = reply.get("context") or {}
        album = item.get("album") or {}
        return {
            "title": item.get("name", ""), "artist": _artists(item) or (item.get("show") or {}).get("name", ""),
            "album": album.get("name", ""), "uri": item.get("uri"), "art": self.art(_image(album.get("images"))),
            "playing": bool(reply.get("is_playing")), "progress_ms": reply.get("progress_ms") or 0, "duration_ms": item.get("duration_ms") or 0,
            "shuffle": bool(reply.get("shuffle_state")), "volume": device.get("volume_percent"),
            "device": device.get("name"), "context": context.get("uri"),
        }

    def search(self, query: str, limit: int = 8) -> dict:
        query = query.strip()
        if not query:
            return {"tracks": [], "playlists": [], "albums": [], "artists": []}
        reply = self._call("search", q=query[:100], type="track,playlist,album,artist", limit=max(1, min(limit, 20))) or {}

        def items(key):
            return [item for item in (reply.get(key) or {}).get("items") or [] if item and item.get("uri")]

        return {
            "tracks": [{"uri": t["uri"], "title": t.get("name", ""), "detail": _artists(t), "art": _image((t.get("album") or {}).get("images"), True)}
                       for t in items("tracks")],
            "playlists": [{"uri": p["uri"], "title": p.get("name", ""), "detail": "by " + ((p.get("owner") or {}).get("display_name") or "Spotify"),
                           "art": _image(p.get("images"), True)} for p in items("playlists")],
            "albums": [{"uri": a["uri"], "title": a.get("name", ""), "detail": _artists(a), "art": _image(a.get("images"), True)} for a in items("albums")],
            "artists": [{"uri": a["uri"], "title": a.get("name", ""), "detail": "artist", "art": _image(a.get("images"), True)} for a in items("artists")],
        }

    def playlists(self) -> list[dict]:
        reply = self._call("current_user_playlists", limit=50) or {}
        return [{"uri": p["uri"], "title": p.get("name", ""), "detail": f"{(p.get('tracks') or {}).get('total', 0)} songs",
                 "art": _image(p.get("images"), True)} for p in reply.get("items") or [] if p and p.get("uri")]

    def with_art(self, entries: list[dict]) -> list[dict]:
        """Swap each entry's art address for the image itself, for the few the window shows. Fetched side by side."""
        from concurrent.futures import ThreadPoolExecutor

        if not entries:
            return []
        with ThreadPoolExecutor(max_workers=min(8, len(entries))) as pool:
            images = list(pool.map(lambda entry: self.art(entry.get("art")), entries))
        return [{**entry, "art": image} for entry, image in zip(entries, images)]

    # ---------------------------------------------------------------- playing

    def _device(self) -> str | None:
        """The device to play on: none needed when one is active, else the first one Spotify knows about."""
        devices = (self._call("devices") or {}).get("devices") or []
        if any(device.get("is_active") for device in devices):
            return None
        if not devices:
            raise PlayerError("Spotify is not open anywhere. Open Spotify on this computer or your phone, then try again.")
        return devices[0].get("id")

    def devices(self) -> list[dict]:
        return [{"id": d.get("id"), "name": d.get("name", ""), "type": d.get("type", ""), "active": bool(d.get("is_active"))}
                for d in (self._call("devices") or {}).get("devices") or [] if d.get("id")]

    def transfer(self, device_id: str) -> None:
        self._call("transfer_playback", device_id, force_play=False)

    def play(self, uri: str) -> None:
        kind = kind_of(uri)
        device = self._device()
        if kind == "track":
            self._call("start_playback", device_id=device, uris=[uri])
        else:
            self._call("start_playback", device_id=device, context_uri=uri)

    def control(self, action: str, value: int | None = None) -> None:
        if action == "toggle":
            now = self._call("current_playback")
            action = "pause" if now and now.get("is_playing") else "play"
        if action == "play":
            self._call("start_playback", device_id=self._device())
        elif action == "pause":
            self._call("pause_playback")
        elif action == "next":
            self._call("next_track")
        elif action == "previous":
            self._call("previous_track")
        elif action in ("shuffle_on", "shuffle_off"):
            self._call("shuffle", action == "shuffle_on")
        elif action == "volume":
            if value is None:
                raise PlayerError("Say how loud, from 0 to 100.")
            self._call("volume", max(0, min(100, int(value))))
        else:
            raise PlayerError(f"Unknown player action: {action}")
