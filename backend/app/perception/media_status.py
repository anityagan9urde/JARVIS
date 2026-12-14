"""Is anything playing? Windows' media status, for song swipes.

True: a media session (the Spotify app, a browser tab, any player) is playing. False: none is.
None: unknown, because the winrt packages are missing or Windows did not answer in time. The caller decides.
"""
from __future__ import annotations

import asyncio
import logging
import threading

log = logging.getLogger(__name__)
_warned = False


async def _any_playing() -> bool:
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status

    manager = await Manager.request_async()
    return any(session.get_playback_info().playback_status == Status.PLAYING for session in manager.get_sessions())


def playing(timeout_s: float = 1.0) -> bool | None:
    global _warned
    answer: list = []

    def ask() -> None:
        try:
            answer.append(asyncio.run(asyncio.wait_for(_any_playing(), timeout_s)))
        except BaseException as exc:   # ImportError, timeout, a COM failure: all unknown
            answer.append(exc)

    thread = threading.Thread(target=ask, name="media-status", daemon=True)
    thread.start()
    thread.join(timeout_s + 0.2)
    result = answer[0] if answer else None
    if isinstance(result, bool):
        return result
    if not _warned:
        _warned = True
        log.warning("Windows' media status is unavailable, so song gestures act without it: %r", result)
    return None
