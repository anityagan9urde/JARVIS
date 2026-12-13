import unittest

import support  # noqa: F401
from app.perception import child
from fake_hands import open_hand
from test_gesture_reader import held, still_palm, swipe, then, window_switch


def raw(hand):
    """Raw (unmirrored) landmarks, as the hand tracker gives them: mirroring them again gives the fake back."""
    return [(1.0 - x, y) for x, y in hand.points]


def feed(stage, frames):
    out = []
    for hand, face, t in frames:
        out += stage.feed([raw(hand)] if hand is not None else [], face, t)
    return out


class GestureStageTests(unittest.TestCase):
    def test_still_palm_then_flick_gives_next(self):
        out = feed(child.GestureStage(), held(then(still_palm(0.35), swipe(0.75, 0.25, 0.3))))
        self.assertEqual([e["gesture"] for e in out if e["kind"] == "gesture"], ["next"])
        self.assertEqual([e["armed"] for e in out if e["kind"] == "hands"], [True])
        first = next(e for e in out if e["kind"] == "gesture")
        self.assertEqual(set(first), {"kind", "gesture", "t", "detail"})

    def test_no_hands_no_events(self):
        stage = child.GestureStage()
        self.assertEqual(stage.feed([], True, 1.0), [])

    def test_abort_mid_taskview_emits_cancel(self):                  # Review Focus 2
        stage = child.GestureStage()
        t = 0.0
        for hand, face, t in window_switch():
            if any(e.get("gesture") == "taskview_open" for e in stage.feed([raw(hand)] if hand else [], face, t)):
                break
        self.assertEqual(stage.reader.state, "taskview")
        self.assertEqual([e["gesture"] for e in stage.abort(t + 0.1) if e["kind"] == "gesture"], ["cancel"])

    def test_abort_when_idle_says_nothing_about_gestures(self):
        self.assertEqual([e for e in child.GestureStage().abort(1.0) if e["kind"] == "gesture"], [])

    def test_active_while_a_hand_is_up_and_for_three_seconds_after(self):
        stage = child.GestureStage()
        self.assertFalse(stage.active(10.0))
        stage.feed([raw(open_hand(0.5, 0.4, 0.2))], True, 10.0)
        self.assertTrue(stage.active(12.9))
        self.assertFalse(stage.active(13.1))


class IntervalTests(unittest.TestCase):
    def test_intervals(self):
        self.assertEqual(child.intervals(8, False, False), (0.125, 0.125))
        self.assertEqual(child.intervals(8, False, True), (0.125, 0.05))
        self.assertEqual(child.intervals(8, True, True), (1 / 15, 0.05))
        self.assertEqual(child.intervals(8, True, False), (1 / 15, 1 / 15))

    def test_the_wait_never_passes_the_next_full_step(self):          # review finding 6
        self.assertAlmostEqual(child.wait_s(0.0, 0.01, 0.05, 0.125), 0.04)
        self.assertAlmostEqual(child.wait_s(0.1, 0.11, 0.05, 0.125), 0.015)
        self.assertEqual(child.wait_s(0.1, 0.2, 0.05, 0.125), 0.0)


if __name__ == "__main__":
    unittest.main()
