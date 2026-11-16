"""One model call at a time, in priority order.

There is one GPU. Callers wait their turn; a lower number goes first, so a
safety check (0) overtakes a normal turn (5), which overtakes background
work (9).
"""
from __future__ import annotations

import asyncio
import heapq
import itertools
from contextlib import asynccontextmanager

_busy = False
_waiting: list[tuple[int, int, asyncio.Future]] = []
_order = itertools.count()


def _hand_over() -> None:
    global _busy
    while _waiting:
        _, _, future = heapq.heappop(_waiting)
        if not future.done():
            future.set_result(None)
            return
    _busy = False


@asynccontextmanager
async def slot(priority: int = 5):
    global _busy
    if _busy:
        future = asyncio.get_running_loop().create_future()
        heapq.heappush(_waiting, (priority, next(_order), future))
        try:
            await future
        except asyncio.CancelledError:
            if future.done() and not future.cancelled():
                _hand_over()  # we were handed the slot just as we were cancelled
            raise
    else:
        _busy = True
    try:
        yield
    finally:
        _hand_over()
