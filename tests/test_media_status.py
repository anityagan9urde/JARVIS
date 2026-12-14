import asyncio
import sys
import time
import unittest
from unittest import mock

import support  # noqa: F401
from app.perception import media_status


class MediaStatusTests(unittest.TestCase):
    def test_unknown_when_the_package_is_missing(self):
        with mock.patch.dict(sys.modules, {"winrt.windows.media.control": None}):
            self.assertIsNone(media_status.playing())

    def test_unknown_when_windows_hangs(self):                      # Review Focus 4
        async def never():
            await asyncio.sleep(10)
        with mock.patch.object(media_status, "_any_playing", never):
            started = time.monotonic()
            self.assertIsNone(media_status.playing(timeout_s=0.2))
            self.assertLess(time.monotonic() - started, 1.0)

    def test_unknown_when_windows_fails(self):
        async def broken():
            raise OSError("no media service")
        with mock.patch.object(media_status, "_any_playing", broken):
            self.assertIsNone(media_status.playing())

    def test_true_and_false_pass_through(self):
        for value in (True, False):
            async def answer(value=value):
                return value
            with mock.patch.object(media_status, "_any_playing", answer):
                self.assertIs(media_status.playing(), value)


if __name__ == "__main__":
    unittest.main()
