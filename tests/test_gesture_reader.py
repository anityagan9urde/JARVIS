import unittest
from dataclasses import replace

import support  # noqa: F401
from fake_hands import bunch, fist, open_hand, pinch
from app.perception.gestures import Event, Settings
from app.perception.gestures import Reader as ArmedReader


def Reader(settings=None):
    """The gesture tests below test each gesture itself, so arming is off; ArmTests tests arming."""
    return ArmedReader(replace(settings or Settings(), arm_hold_s=0.0))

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


def held(frames, seconds=0.25):
    """The hand stays where the frames left it for a moment, as a real hand does after a flick."""
    hand, face, t = frames[-1]
    return frames + [(hand, face, t + i / FPS) for i in range(1, round(seconds * FPS) + 1)]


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


# ---------------------------------------------------------------------- window switch

def bunch_at(cx, cy, scale):
    """A bunch whose fingertips' centre is at (cx, cy)."""
    return bunch(cx, cy + 0.6 * scale, scale)


def window_switch(move_to=(0.5, 0.5), end="open", pull_back=0.8, gone_for=1.0, dropout_at=None, dropout_s=0.0,
                  flicker_open_s=0.0, jump_to=None, swipe_during=False, open_while_dropping=0.0):
    """Palm 0.3 s, bunch 0.1 s, pull back 0.3 s, move 0.5 s, hold 0.2 s, then open (pick) or gone (cancel)."""
    out = []
    clock = [0.0]

    def span(seconds, make):
        start = clock[0]
        for t in frames_between(start, seconds)[1 if out else 0:]:
            out.append((make((t - start) / seconds, t), True, t))
        clock[0] = start + seconds

    small = SCALE * pull_back
    span(0.3, lambda k, t: open_hand(0.5, 0.4, SCALE))
    span(0.1, lambda k, t: bunch_at(0.5, 0.5, SCALE))
    span(0.3, lambda k, t: bunch_at(0.5, 0.5, SCALE + (small - SCALE) * k))

    move_start = clock[0]

    def moving(k, t):
        if dropout_at is not None and dropout_at <= t - move_start < dropout_at + dropout_s:
            return None
        if jump_to is not None and k >= 0.4:
            return bunch_at(jump_to[0], jump_to[1], small)
        return bunch_at(0.5 + (move_to[0] - 0.5) * k, 0.5 + (move_to[1] - 0.5) * k, small)

    span(0.5, moving)
    here = jump_to or move_to
    if flicker_open_s:
        span(flicker_open_s, lambda k, t: open_hand(here[0], here[1], small))
    if swipe_during:
        span(0.25, lambda k, t: open_hand(0.75 - 0.5 * k, 0.4, small))
    span(0.2, lambda k, t: bunch_at(here[0], here[1], small))
    if open_while_dropping:   # the hand relaxes open as it is lowered out of view
        span(0.3, lambda k, t: open_hand(here[0], here[1] + open_while_dropping * k, small))
    if end == "open":
        span(0.3, lambda k, t: open_hand(here[0], here[1], small))
    else:
        span(gone_for, lambda k, t: None)
    return out


def palm_then(frames):
    head = [(open_hand(0.5, 0.4, SCALE), True, t) for t in frames_between(0.0, 0.3)]
    return head + [(hand, face, t + 0.3 + 1 / FPS) for hand, face, t in frames]


class WindowSwitchTests(unittest.TestCase):
    def test_full_switch_pointer(self):
        k = kinds(window_switch(move_to=(0.7, 0.4), end="open"))
        self.assertEqual(k[0], "taskview_open"); self.assertEqual(k[-1], "pick"); self.assertIn("point", k)

    def test_pointer_maps_inner_box(self):
        events = feed(Reader(), window_switch(move_to=(0.8, 0.2), end="open"))
        last = [e for e in events if e.kind == "point"][-1]
        self.assertGreater(last.detail["x"], 0.9); self.assertLess(last.detail["y"], 0.1)
        pick = events[-1]
        self.assertIn("x", pick.detail); self.assertIn("began", pick.detail)

    def test_full_switch_steps(self):
        events = feed(Reader(Settings(select="steps")), window_switch(move_to=(0.5 + 0.17, 0.5), end="open"))
        self.assertEqual([e.detail.get("direction") for e in events if e.kind == "step"], ["right", "right"])
        self.assertNotIn("point", kinds(events)); self.assertNotIn("x", events[-1].detail)

    def test_steps_up(self):
        events = feed(Reader(Settings(select="steps")), window_switch(move_to=(0.5, 0.5 - 0.09), end="open"))
        self.assertEqual([e.detail.get("direction") for e in events if e.kind == "step"], ["up"])

    def test_taskview_event_carries_began(self):
        event = feed(Reader(), window_switch())[0]
        self.assertEqual(event.kind, "taskview_open"); self.assertLess(event.detail["began"], event.t)

    def test_no_pull_back_no_taskview(self):
        self.assertNotIn("taskview_open", kinds(window_switch(pull_back=1.0, end="open")))

    def test_drop_hand_cancels_once(self):             # Review Focus 1
        self.assertEqual(kinds(window_switch(end="gone", gone_for=1.0)).count("cancel"), 1)

    def test_one_missing_frame_does_not_cancel(self):
        self.assertNotIn("cancel", kinds(window_switch(end="open", dropout_at=0.1, dropout_s=0.1)))

    def test_open_flicker_does_not_pick(self):         # Review Focus 2
        k = kinds(window_switch(end="gone", gone_for=1.0, flicker_open_s=0.05))
        self.assertNotIn("pick", k); self.assertEqual(k[-1], "cancel")

    def test_hand_jump_moves_nothing(self):            # Review Focus 5
        events = feed(Reader(Settings(select="steps")), window_switch(jump_to=(0.9, 0.5), end="open"))
        self.assertNotIn("step", kinds(events))

    def test_no_swipe_while_switching(self):
        self.assertNotIn("next", kinds(window_switch(swipe_during=True, end="open")))

    def test_pinch_does_not_start_a_switch(self):
        k = kinds(palm_then(pinch_move(dy=0.0, seconds=0.5)))
        self.assertNotIn("taskview_open", k)

    def test_swipe_still_works_after_a_held_palm(self):
        self.assertEqual(kinds(palm_then(swipe(0.5, 0.0, 0.3))), ["next"])

    def test_no_face_no_switch(self):
        frames = [(hand, False, t) for hand, _, t in window_switch(end="open")]
        self.assertEqual(kinds(frames), [])

    def test_states_through_a_switch(self):
        reader, seen = Reader(), []
        for hand, face, t in window_switch(end="open"):
            reader.update(hand, face, t)
            if not seen or seen[-1] != reader.state:
                seen.append(reader.state)
        self.assertEqual(seen, ["idle", "palm", "bunched", "taskview", "idle"])


class ReviewFixTests(unittest.TestCase):
    def test_two_hands_flipping_make_no_swipe(self):       # Review Focus 5, swipes
        frames = []
        for i, t in enumerate(frames_between(0.0, 1.0)):
            frames.append((open_hand(0.25 if i % 2 else 0.75, 0.4, SCALE), True, t))
        self.assertEqual(kinds(frames), [])

    def test_hand_switch_makes_no_volume_steps(self):      # Review Focus 5, volume
        frames = pinch_frames(dy=0.0, seconds=0.3)
        frames += [(pinch(0.5, 0.7, SCALE), True, t) for t in frames_between(0.3 + 1 / FPS, 1.0)]
        self.assertEqual(kinds(frames), [])

    def test_face_miss_during_palm_still_switches(self):   # face needed to start, not to carry on
        frames = window_switch(end="open")
        frames = [(h, False if 0.25 <= t < 0.5 else f, t) for h, f, t in frames]
        self.assertIn("taskview_open", kinds(frames))

    def test_short_face_miss_during_palm_hold_does_not_reset(self):
        frames = [(h, False if 0.1 <= t < 0.2 else f, t) for h, f, t in window_switch(end="open")]
        self.assertIn("taskview_open", kinds(frames))

    def test_abort_cancels_an_open_taskview_once(self):
        reader = Reader()
        frames = window_switch(end="open")
        cut = next(i for i, (h, f, t) in enumerate(frames) if t > 1.0)
        events = feed(reader, frames[:cut])
        self.assertEqual(reader.state, "taskview")
        self.assertEqual([e.kind for e in reader.abort(1.05)], ["cancel"])
        self.assertEqual(reader.state, "idle")
        self.assertEqual(reader.abort(1.1), [])

    def test_abort_outside_taskview_sends_nothing(self):
        reader = Reader()
        feed(reader, pinch_move(dy=0.0, seconds=0.2))
        self.assertEqual(reader.abort(0.3), [])
        self.assertEqual(reader.state, "idle")


class RoundTwoTests(unittest.TestCase):
    def test_palm_hiding_the_face_still_switches(self):   # close up, the raised palm covers the face
        frames = [(None, True, 0.0)] + [(h, False, t + 0.5) for h, f, t in window_switch(end="open")]
        self.assertIn("taskview_open", kinds(frames))

    def test_face_gone_long_ago_starts_nothing(self):
        frames = [(open_hand(0.5, 0.4, SCALE), True, 0.0)]
        frames += [(h, False, t + 3.0) for h, f, t in swipe(0.75, 0.25, 0.3)]
        self.assertEqual(kinds(frames), [])

    def test_small_flick_is_a_swipe(self):                 # about one hand width is enough
        self.assertEqual(kinds(held(swipe(from_x=0.55, to_x=0.37, seconds=0.2))), ["next"])

    def test_small_flick_scales_with_hand_size(self):      # the same flick from a hand far away is smaller in the frame
        frames = held([(open_hand(0.55 - 0.09 * (t / 0.2), 0.4, 0.1), True, t) for t in frames_between(0.0, 0.2)])
        self.assertEqual(kinds(frames), ["next"])

    def test_tiny_jitter_is_not_a_swipe(self):
        self.assertEqual(kinds(swipe(from_x=0.55, to_x=0.48, seconds=0.2)), [])

    def test_small_move_reaches_the_screen_edge(self):     # pointer: small hand moves cover the screen
        events = feed(Reader(), window_switch(move_to=(0.5 + 0.16, 0.5), end="open"))
        last = [e for e in events if e.kind == "point"][-1]
        self.assertGreater(last.detail["x"], 0.97)
        self.assertAlmostEqual(last.detail["y"], 0.5, delta=0.05)

    def test_pointer_starts_in_the_middle(self):
        events = feed(Reader(), window_switch(move_to=(0.5, 0.5), end="open"))
        first = [e for e in events if e.kind == "point"][0]
        self.assertAlmostEqual(first.detail["x"], 0.5, delta=0.02)


class RoundFourTests(unittest.TestCase):
    def test_hand_opening_as_it_drops_cancels(self):     # the failed cancels in the window-only session
        k = kinds(window_switch(end="gone", gone_for=1.0, open_while_dropping=0.12))
        self.assertNotIn("pick", k); self.assertEqual(k[-1], "cancel")

    def test_still_open_hand_picks(self):
        self.assertEqual(kinds(window_switch(end="open"))[-1], "pick")

    def test_open_hand_rising_slightly_still_picks(self):  # real picks drift up a little as the fingers spread
        self.assertEqual(kinds(window_switch(end="open", open_while_dropping=-0.03))[-1], "pick")


class RoundFiveTests(unittest.TestCase):
    def test_light_pull_opens_taskview(self):             # 10% smaller is enough
        self.assertIn("taskview_open", kinds(window_switch(pull_back=0.89, end="open")))

    def test_slower_pull_within_a_second_opens(self):
        frames = window_switch(end="open")
        # stretch the 0.3 s pull back to 0.8 s by holding the bunch longer first
        k = kinds(palm_then([(bunch_at(0.5, 0.5, SCALE), True, t) for t in frames_between(0.0, 0.5)]
                            + [(bunch_at(0.5, 0.5, SCALE * (1 - 0.15 * k)), True, 0.5 + 0.3 * k)
                               for k in [i / 9 for i in range(1, 10)]]))
        self.assertIn("taskview_open", k)

    def test_half_hand_flick_is_a_swipe(self):            # shorter distance for songs
        self.assertEqual(kinds(held(swipe(from_x=0.55, to_x=0.43, seconds=0.15))), ["next"])
        self.assertEqual(kinds(held(swipe(from_x=0.43, to_x=0.55, seconds=0.15))), ["previous"])


class WindUpTests(unittest.TestCase):
    def wind_up(self, first_to, then_to):
        frames = swipe(0.55, first_to, 0.08)
        return frames + swipe(first_to, then_to, 0.2, start=0.08 + 1 / FPS)

    def test_wind_up_left_then_swipe_right_is_previous(self):   # the stolen swipes of the full session
        self.assertEqual(kinds(self.wind_up(0.44, 0.75)), ["previous"])

    def test_wind_up_right_then_swipe_left_is_next(self):
        self.assertEqual(kinds(self.wind_up(0.66, 0.35)), ["next"])

    def test_small_return_after_a_swipe_keeps_it(self):          # drifting back a little is not a wind-up
        self.assertEqual(kinds(self.wind_up(0.40, 0.44)), ["next"])

    def test_swipe_waits_for_confirmation(self):
        events = feed(Reader(), swipe(0.55, 0.43, 0.1) + [(open_hand(0.43, 0.4, SCALE), True, 0.1 + i / FPS) for i in range(1, 15)])
        self.assertEqual([e.kind for e in events], ["next"])
        self.assertGreaterEqual(events[0].t - events[0].detail["began"], Settings().swipe_confirm_s)


class FastStrokeTests(unittest.TestCase):
    def stroke(self, gap_maker):
        """Open hand at 0.45, a fast stroke to 0.8 in 0.2 s whose middle frames are lost or blurred, then held."""
        frames = [(open_hand(0.45, 0.4, SCALE), True, t) for t in frames_between(0.0, 0.1)]
        for i, t in enumerate(frames_between(0.1 + 1 / FPS, 0.2)):
            x = 0.45 + 0.35 * (i + 1) / 7
            frames.append((gap_maker(x) if 1 <= i <= 4 else open_hand(x, 0.4, SCALE), True, t))
        return held(frames)

    def test_fast_swipe_with_lost_frames_counts(self):       # the tracker drops a fast hand for a few frames
        self.assertEqual(kinds(self.stroke(lambda x: None)), ["previous"])

    def test_fast_swipe_with_blurred_frames_counts(self):    # or reads it as no shape
        self.assertEqual(kinds(self.stroke(lambda x: fist(x, 0.4, SCALE))), ["previous"])

    def test_fast_fist_is_not_a_swipe(self):
        frames = held([(fist(0.45 + 0.35 * t / 0.2, 0.4, SCALE), True, t) for t in frames_between(0.0, 0.2)])
        self.assertEqual(kinds(frames), [])


# ---------------------------------------------------------------------- arming: a raised, still palm first

def still_palm(seconds, x=0.75, y=0.4, start=0.0):
    return [(open_hand(x, y, SCALE), True, t) for t in frames_between(start, seconds)]


def then(first, frames):
    """frames shifted to start one frame after first ends."""
    t0 = first[-1][2] + 1 / FPS - frames[0][2]
    return first + [(hand, face, t + t0) for hand, face, t in frames]


def armed_kinds(frames, settings=None):
    return [e.kind for e in feed(ArmedReader(settings), frames)]


class ArmTests(unittest.TestCase):
    def test_flick_without_a_pause_does_nothing(self):          # the watch session's stray song changes
        self.assertEqual(armed_kinds(held(swipe(0.75, 0.25, 0.3))), [])

    def test_pause_then_flick_changes_the_song(self):
        self.assertEqual(armed_kinds(held(then(still_palm(0.35), swipe(0.75, 0.25, 0.3)))), ["next"])
        self.assertEqual(armed_kinds(held(then(still_palm(0.35, x=0.25), swipe(0.25, 0.75, 0.3)))), ["previous"])

    def test_too_short_a_pause_does_nothing(self):
        self.assertEqual(armed_kinds(held(then(still_palm(0.15), swipe(0.75, 0.25, 0.3)))), [])

    def test_a_drifting_palm_does_not_arm(self):                 # a hand moving about while talking
        drift = [(open_hand(0.85 - 0.1 * (t / 0.5), 0.4, SCALE), True, t) for t in frames_between(0.0, 0.5)]
        self.assertEqual(armed_kinds(held(then(drift, swipe(0.75, 0.25, 0.3)))), [])

    def test_a_low_palm_does_not_arm(self):                      # accidental triggers had the hand low in the frame
        low = still_palm(0.5, y=0.95)
        flick = [(open_hand(0.75 - 0.5 * (t / 0.3), 0.95, SCALE), True, t) for t in frames_between(0.0, 0.3)]
        self.assertEqual(armed_kinds(held(then(low, flick))), [])

    def test_arming_runs_out(self):
        away = [(None, True, t) for t in frames_between(0.0, 5.5)]
        self.assertEqual(armed_kinds(held(then(then(still_palm(0.35), away), swipe(0.75, 0.25, 0.3)))), [])

    def test_a_gesture_keeps_it_armed(self):                     # skip two songs with one pause
        away = [(None, True, t) for t in frames_between(0.0, 1.0)]          # no new pause in between
        first = then(held(then(still_palm(0.35), swipe(0.75, 0.25, 0.3))), away)
        self.assertEqual(armed_kinds(held(then(first, swipe(0.75, 0.25, 0.3)))), ["next", "next"])

    def test_volume_needs_arming(self):
        self.assertEqual(armed_kinds(pinch_move(-0.13, 0.6)), [])
        self.assertEqual(armed_kinds(then(still_palm(0.35, x=0.5), pinch_move(-0.13, 0.6))),
                         ["volume_up"] * 3)

    def test_window_switch_needs_arming(self):
        self.assertEqual(armed_kinds(window_switch(), Settings(arm_hold_s=0.5)), [])   # its palm is held 0.3 s
        self.assertEqual([k for k in armed_kinds(window_switch()) if k != "point"], ["taskview_open", "pick"])

    def test_armed_shows_on_the_reader(self):
        reader = ArmedReader()
        feed(reader, still_palm(0.35))
        self.assertTrue(reader.armed(0.4))
        self.assertFalse(reader.armed(0.4 + 5.5))

    def test_arming_can_be_turned_off(self):
        self.assertEqual(armed_kinds(held(swipe(0.75, 0.25, 0.3)), Settings(arm_hold_s=0.0)), ["next"])


class PinchArmTests(unittest.TestCase):
    def test_still_pinch_arms_volume(self):          # round six: volume was pinched straight away, with no palm first
        still = [(pinch(0.5, 0.4, SCALE), True, t) for t in frames_between(0.0, 0.3)]
        self.assertEqual(armed_kinds(then(still, pinch_move(-0.13, 0.6))), ["volume_up"] * 3)

    def test_moving_pinch_does_not_arm(self):
        self.assertEqual(armed_kinds(pinch_move(-0.13, 0.6) + pinch_move(0.13, 0.6, start=0.6 + 1 / FPS)), [])
