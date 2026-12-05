import random
import unittest

import support  # noqa: F401  (puts the worker on the path)

from app.room import gestures, will


class Recorder:
    def __init__(self):
        self.moves = []

    def move(self, pan, tilt, seconds):
        self.moves.append((pan, tilt, seconds))


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class GestureTests(unittest.TestCase):
    def test_every_gesture_returns_the_head_where_it_was(self):
        for feeling, steps in gestures.LIBRARY.items():
            pan = sum(step[0] * step[2] for step in steps)
            tilt = sum(step[1] * step[2] for step in steps)
            self.assertAlmostEqual(pan, 0.0, places=6, msg=feeling)
            self.assertAlmostEqual(tilt, 0.0, places=6, msg=feeling)

    def test_gestures_are_gentle_and_short(self):
        for feeling, steps in gestures.LIBRARY.items():
            self.assertTrue(all(abs(step[0]) <= 0.6 and abs(step[1]) <= 0.6 for step in steps), feeling)
            self.assertLessEqual(sum(step[2] for step in steps), 4.0, feeling)

    def test_the_spec_feelings_all_exist(self):
        for feeling in ("no", "yes", "excited", "curious", "thinking", "sad", "greeting"):
            self.assertIn(feeling, gestures.LIBRARY)

    def test_playing_a_gesture_moves_and_pauses(self):
        camera, clock = Recorder(), Clock()
        player = gestures.Player(camera, clock=clock, sleep=clock.sleep)
        self.assertTrue(player.play("thinking"))
        self.assertTrue(camera.moves)
        self.assertTrue(clock.slept)  # the pause step waits without moving

    def test_the_motor_budget(self):
        camera, clock = Recorder(), Clock()
        player = gestures.Player(camera, clock=clock, sleep=clock.sleep)
        self.assertTrue(player.play("yes"))
        self.assertFalse(player.play("no"))  # less than three seconds later
        clock.now += 3.5
        self.assertTrue(player.play("no"))
        for _ in range(10):
            clock.now += 3.5
            player.play("excited")
        self.assertLessEqual(len([at for at in player.history if clock.now - at < 60]), gestures.MAX_MOVES_PER_MINUTE)

    def test_unknown_feelings_are_refused(self):
        with self.assertRaises(ValueError):
            gestures.Player(Recorder()).play("dance")


def context(**values):
    base = {"enabled": True, "quiet": False, "safety": False, "owner_at_desk": True, "motion": None, "views": {"desk", "window"}}
    base.update(values)
    return base


class WillTests(unittest.TestCase):
    def make(self, seed=1):
        return will.Will(rng=random.Random(seed), start=0.0)

    def run_for(self, engine, seconds, step=5.0, **values):
        actions = []
        t = engine.now
        end = t + seconds
        while t < end:
            t += step
            action = engine.tick(t, context(**values))
            if action:
                actions.append((t, action))
        return actions

    def test_quiet_hours_and_the_switch_mean_stillness(self):
        self.assertEqual(self.run_for(self.make(), 3600, quiet=True), [])
        self.assertEqual(self.run_for(self.make(), 3600, enabled=False), [])

    def test_safety_brings_the_head_back_to_the_desk_and_holds_it(self):
        engine = self.make()
        engine.at = "window"
        actions = self.run_for(engine, 600, safety=True, quiet=True)
        self.assertEqual(actions[0][1], ("go", "desk"))
        self.assertEqual(len(actions), 1)  # once there, it stays

    def test_motion_draws_a_look(self):
        engine = self.make()
        action = engine.tick(5.0, context(motion=(0.08, 0.9)))
        self.assertEqual(action[0], "turn")
        self.assertGreater(action[1], 0)  # toward the right of the picture
        self.assertIsNone(engine.tick(10.0, context(motion=(0.08, 0.9))))  # not every twitch

    def test_boredom_brings_short_glances_out_of_the_window(self):
        actions = self.run_for(self.make(), 1800)
        kinds = [action for _, action in actions]
        self.assertIn(("go", "window"), kinds)
        moves = [(t, action) for t, action in actions if action[0] != "note"]  # a note is taken while looking
        for (t, action), following in zip(moves, moves[1:]):
            if action == ("go", "window"):
                self.assertEqual(following[1], ("go", "desk"))
                self.assertLessEqual(following[0] - t, will.GLANCE_MAX_S + 5)

    def test_without_a_window_view_it_scans_instead(self):
        kinds = [action for _, action in self.run_for(self.make(), 1800, views={"desk"})]
        self.assertIn(("scan",), kinds)
        self.assertNotIn(("go", "window"), kinds)

    def test_window_notes_are_rare(self):
        engine = self.make()
        notes = [action for _, action in self.run_for(engine, 4 * 3600) if action == ("note", "window")]
        self.assertGreaterEqual(len(notes), 1)
        self.assertLessEqual(len(notes), 4 * 3600 / will.NOTE_EVERY_S + 1)

    def test_timing_is_not_scripted(self):
        first = [t for t, action in self.run_for(self.make(seed=1), 3600) if action == ("go", "window")]
        second = [t for t, action in self.run_for(self.make(seed=2), 3600) if action == ("go", "window")]
        self.assertNotEqual(first, second)


class DriftingHead:
    """Like the real C200: nods do not come back exactly, but it reports where it points and can move back."""

    def __init__(self):
        self.at = [0.0, 0.0]
        self.moves = []
        self.corrections = 0

    def move(self, pan, tilt, seconds):
        self.moves.append((pan, tilt, seconds))
        self.at[0] += pan * seconds
        self.at[1] += tilt * seconds * (1.4 if tilt > 0 else 1.0)   # up travels further than down

    def position(self):
        return tuple(self.at)

    def go_to(self, target):
        self.corrections += 1
        self.at = list(target)


class ReturnTests(unittest.TestCase):
    def test_a_gesture_ends_exactly_where_it_began(self):
        head, clock = DriftingHead(), Clock()
        player = gestures.Player(head, clock=clock, sleep=clock.sleep)
        player.play("yes")
        self.assertEqual(head.position(), (0.0, 0.0))
        self.assertEqual(head.corrections, 1)

    def test_drift_smaller_than_the_cameras_step_is_left_alone(self):
        head, clock = DriftingHead(), Clock()
        head.at = [0.0, 0.0]
        player = gestures.Player(head, clock=clock, sleep=clock.sleep)
        original = head.move
        head.move = lambda pan, tilt, seconds: original(pan, tilt * 0.0, seconds) or head.at.__setitem__(0, head.at[0] + 0.002 * (1 if pan else 0))  # 0.006 over three moves: under the step
        player.play("no")
        self.assertEqual(head.corrections, 0)

    def test_no_correction_when_nothing_drifted(self):
        camera, clock = Recorder(), Clock()   # no position support at all
        self.assertTrue(gestures.Player(camera, clock=clock, sleep=clock.sleep).play("no"))

    def test_tilt_gestures_are_smaller_than_pan_gestures(self):
        # The C200 tilts about four times further than it pans for the same command.
        for feeling, steps in gestures.LIBRARY.items():
            tilt_travel = sum(abs(step[1]) * step[2] for step in steps)
            self.assertLessEqual(tilt_travel, 0.3, feeling)
