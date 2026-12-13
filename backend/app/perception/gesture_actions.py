"""Gesture events to Windows input: Task View, arrows, Enter, Esc, one click, and the media keys. Nothing else.

`Keys` is the small surface the actions need; `WinKeys` is the real one through `SendInput`. Tests pass a fake.
Song swipes act only while something is playing, as `playing` says; when it cannot tell (None), they act anyway.
`GestureListener` is the perception listener that feeds the actions in the worker.
Windows will not deliver this input to a window running as administrator; that is accepted, not worked around.
"""
from __future__ import annotations

import logging
from typing import Callable, Protocol

from .gestures import Event

log = logging.getLogger(__name__)

LWIN, TAB, RETURN, ESCAPE = 0x5B, 0x09, 0x0D, 0x1B
LEFT, UP, RIGHT, DOWN = 0x25, 0x26, 0x27, 0x28
MEDIA_NEXT_TRACK, MEDIA_PREV_TRACK, VOLUME_DOWN, VOLUME_UP = 0xB0, 0xB1, 0xAE, 0xAF

MEDIA = {"next": MEDIA_NEXT_TRACK, "previous": MEDIA_PREV_TRACK, "volume_up": VOLUME_UP, "volume_down": VOLUME_DOWN}
ARROWS = {"left": LEFT, "up": UP, "right": RIGHT, "down": DOWN}
EXTENDED = {LWIN, LEFT, UP, RIGHT, DOWN, MEDIA_NEXT_TRACK, MEDIA_PREV_TRACK, VOLUME_DOWN, VOLUME_UP}


class Keys(Protocol):
    def press(self, *vks: int) -> None: ...
    def pointer(self) -> tuple[int, int]: ...
    def move_pointer(self, x: int, y: int) -> None: ...
    def click(self) -> None: ...
    def monitor(self, x: int, y: int) -> tuple[int, int, int, int]: ...


class Actions:
    def __init__(self, keys: Keys, dry: bool = False, playing: Callable[[], bool | None] | None = None):
        self.keys = keys
        self.dry = dry
        self.playing = playing
        self.taskview_open = False
        self._saved: tuple[int, int] | None = None              # the pointer when Task View opened
        self._screen: tuple[int, int, int, int] | None = None   # the monitor it was on
        self._moved = False                                      # the pointer was moved since then

    def handle(self, event: Event) -> str | None:
        kind, detail = event.kind, event.detail
        if kind in ("next", "previous") and self.playing is not None and self.playing() is False:
            return None
        if kind == "taskview_open":
            self.taskview_open = True
        elif kind in ("pick", "cancel"):
            self.taskview_open = False
        if kind in MEDIA:
            return self._do(kind.replace("_", " "), lambda: self.keys.press(MEDIA[kind]))
        if kind == "taskview_open":
            def open_view():
                self._saved = self.keys.pointer()
                self._screen = self.keys.monitor(*self._saved)
                self._moved = False
                self.keys.press(LWIN, TAB)
            return self._do("Task View", open_view)
        if kind == "point":
            return self._do(None, lambda: self._move(detail["x"], detail["y"]))
        if kind == "step":
            direction = detail.get("direction")
            if direction not in ARROWS:
                return None
            return self._do(f"arrow {direction}", lambda: self.keys.press(ARROWS[direction]))
        if kind == "pick":
            if "x" in detail:
                def click():
                    self._move(detail["x"], detail["y"])
                    self.keys.click()
                return self._do("pick (click)", click)
            return self._do("pick (Enter)", lambda: self.keys.press(RETURN))
        if kind == "cancel":
            def cancel():
                self.keys.press(ESCAPE)
                if self._saved is not None and self._moved:
                    self.keys.move_pointer(*self._saved)
            return self._do("cancel (Esc)", cancel)
        return None

    def _move(self, x: float, y: float) -> None:
        if self._screen is None:
            self._saved = self.keys.pointer()
            self._screen = self.keys.monitor(*self._saved)
        left, top, right, bottom = self._screen
        self.keys.move_pointer(round(left + x * (right - left)), round(top + y * (bottom - top)))
        self._moved = True

    def _do(self, said: str | None, act) -> str | None:
        if self.dry:
            return f"would send {said}" if said else None
        act()
        return f"sent {said}" if said else None


class GestureListener:
    """A perception listener: gesture events become input while `enabled()`; Task View is closed when the camera stops."""

    def __init__(self, actions: Actions, enabled: Callable[[], bool]):
        self.actions = actions
        self.enabled = enabled

    def on_perception(self, kind: str, event: dict) -> None:
        try:
            if kind == "gesture":
                # A cancel always closes an open Task View, even once gestures were turned off: that is how it closes.
                if self.enabled() or (event.get("gesture") == "cancel" and self.actions.taskview_open):
                    self.actions.handle(Event(event["gesture"], float(event.get("t", 0.0)), dict(event.get("detail") or {})))
            elif (kind == "stopped" or (kind == "status" and event.get("camera") == "paused")) and self.actions.taskview_open:
                self.actions.handle(Event("cancel", 0.0, {}))
        except Exception:
            log.exception("A gesture action failed")


class WinKeys:
    """The real input, through user32. Windows only."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        try:   # real pixels, so the pointer and the monitor rectangles agree on scaled displays
            self.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass

        ULONG_PTR = ctypes.c_size_t

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("u",)
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        self.KEYBDINPUT, self.MOUSEINPUT, self.INPUT, self.MONITORINFO = KEYBDINPUT, MOUSEINPUT, INPUT, MONITORINFO
        self.POINT = wintypes.POINT
        self.user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
        self.user32.SendInput.restype = wintypes.UINT
        self.user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
        self.user32.MonitorFromPoint.restype = wintypes.HMONITOR
        self.user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MONITORINFO))

    def _send(self, inputs: list) -> None:
        array = (self.INPUT * len(inputs))(*inputs)
        sent = self.user32.SendInput(len(inputs), array, self._ctypes.sizeof(self.INPUT))
        if sent != len(inputs):
            raise OSError(f"SendInput sent {sent} of {len(inputs)} (error {self._ctypes.get_last_error()})")

    def _key(self, vk: int, up: bool):
        flags = (0x0001 if vk in EXTENDED else 0) | (0x0002 if up else 0)   # EXTENDEDKEY, KEYUP
        return self.INPUT(type=1, ki=self.KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0))

    def press(self, *vks: int) -> None:
        self._send([self._key(vk, False) for vk in vks] + [self._key(vk, True) for vk in reversed(vks)])

    def pointer(self) -> tuple[int, int]:
        point = self.POINT()
        self.user32.GetCursorPos(self._ctypes.byref(point))
        return point.x, point.y

    def move_pointer(self, x: int, y: int) -> None:
        self.user32.SetCursorPos(int(x), int(y))

    def click(self) -> None:
        mouse = lambda flags: self.INPUT(type=0, mi=self.MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0))
        self._send([mouse(0x0002), mouse(0x0004)])   # LEFTDOWN, LEFTUP

    def monitor(self, x: int, y: int) -> tuple[int, int, int, int]:
        handle = self.user32.MonitorFromPoint(self.POINT(int(x), int(y)), 2)   # MONITOR_DEFAULTTONEAREST
        info = self.MONITORINFO()
        info.cbSize = self._ctypes.sizeof(self.MONITORINFO)
        self.user32.GetMonitorInfoW(handle, self._ctypes.byref(info))
        r = info.rcMonitor
        return r.left, r.top, r.right, r.bottom
