import unittest

from fake_hands import bunch, open_hand, pinch
from reader import Event, Reader, Settings

FPS = 30.0
SCALE = 0.2


def frames_between(start: float, seconds: float):
    """Timestamps from start to start + seconds inclusive, at FPS."""
    count = max(1, round(seconds * FPS))
    return [start + seconds * i / count for i in range(count + 1)]


def feed(reader, frames):
    events = []
    for hand, face, t in frames:
        events += reader.update(hand, face, t)
    return events


def kinds(frames_or_events):
    items = list(frames_or_events)
    if items and not isinstance(items[0], Event):
        items = feed(Reader(), items)
    return [e.kind for e in items]


def swipe(from_x, to_x, seconds, dy=0.0, face=True, start=0.0):
    out = []
    for t in frames_between(start, seconds):
        k = (t - start) / seconds
        out.append((open_hand(from_x + (to_x - from_x) * k, 0.4 + dy * k, SCALE), face, t))
    return out


def pinch_frames(dy, seconds, start=0.0, face=True, face_after=None):
    out = []
    for t in frames_between(start, seconds):
        k = (t - start) / seconds
        seen = face if face_after is None or t - start >= face_after else True
        out.append((pinch(0.5, 0.4 + dy * k, SCALE), seen, t))
    return out


def pinch_move(dy, seconds, face_after=None, face=True, start=0.0):
    return pinch_frames(dy, seconds, start=start, face=face, face_after=face_after)


def raw_motion_after(dy, start=0.45, seconds=0.5):
    """An open (not pinching) hand moving vertically after the pinch was lost."""
    return [(open_hand(0.5, 0.4 + dy * (t - start) / seconds, SCALE), True, t) for t in frames_between(start, seconds)]


class SwipeTests(unittest.TestCase):
    def test_swipe_left_is_next_right_is_previous(self):
        self.assertEqual(kinds(swipe(from_x=0.75, to_x=0.25, seconds=0.3)), ["next"])
        self.assertEqual(kinds(swipe(from_x=0.25, to_x=0.75, seconds=0.3)), ["previous"])

    def test_slow_drift_is_not_a_swipe(self):          # Review Focus 4
        self.assertEqual(kinds(swipe(from_x=0.75, to_x=0.25, seconds=1.5)), [])

    def test_diagonal_is_not_a_swipe(self):
        self.assertEqual(kinds(swipe(from_x=0.7, to_x=0.3, seconds=0.3, dy=0.35)), [])

    def test_no_face_no_swipe(self):
        self.assertEqual(kinds(swipe(0.75, 0.25, 0.3, face=False)), [])

    def test_one_swipe_per_cooldown(self):
        self.assertEqual(kinds(swipe(0.75, 0.25, 0.3) + swipe(0.75, 0.25, 0.3, start=0.4)), ["next"])

    def test_swipe_again_after_cooldown(self):
        self.assertEqual(kinds(swipe(0.75, 0.25, 0.3) + swipe(0.75, 0.25, 0.3, start=1.5)), ["next", "next"])

    def test_swipe_event_carries_began(self):
        event = feed(Reader(), swipe(0.75, 0.25, 0.3))[0]
        self.assertLess(event.detail["began"], event.t)


class VolumeTests(unittest.TestCase):
    def test_pinch_up_three_steps(self):
        self.assertEqual(kinds(pinch_move(dy=-0.12, seconds=1.0)), ["volume_up"] * 3)

    def test_pinch_down_two_steps(self):
        self.assertEqual(kinds(pinch_move(dy=0.08, seconds=1.0)), ["volume_down"] * 2)

    def test_pinch_rate_is_capped(self):
        self.assertLessEqual(len(kinds(pinch_move(dy=-0.6, seconds=0.5))), 4)

    def test_volume_stops_when_hand_lost(self):        # Review Focus 1
        events = feed(Reader(), pinch_frames(dy=-0.04, seconds=0.3) + [(None, True, 0.4)] + raw_motion_after(dy=-0.3))
        self.assertEqual(kinds(events), ["volume_up"])

    def test_face_lost_mid_volume_keeps_going(self):   # Review Focus 3
        self.assertEqual(kinds(pinch_move(dy=-0.08, seconds=0.6, face_after=0.1, face=False)), ["volume_up"] * 2)

    def test_no_face_no_volume(self):
        self.assertEqual(kinds(pinch_move(dy=-0.12, seconds=1.0, face=False)), [])

    def test_no_swipe_right_after_volume(self):
        self.assertEqual(kinds(pinch_move(dy=-0.04, seconds=0.3) + swipe(0.75, 0.25, 0.3, start=0.5)), ["volume_up"])

    def test_state_shows_volume(self):
        reader = Reader()
        feed(reader, pinch_move(dy=0.0, seconds=0.2))
        self.assertEqual(reader.state, "volume")


class SettingsTests(unittest.TestCase):
    def test_overrides(self):
        self.assertEqual(Settings.with_overrides({"swipe_travel": "0.5"}).swipe_travel, 0.5)
        with self.assertRaises(ValueError):
            Settings.with_overrides({"nope": "1"})


if __name__ == "__main__":
    unittest.main()
