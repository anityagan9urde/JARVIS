import unittest

import support  # noqa: F401  (puts the worker on the path)

from app.health.checks import air, asleep, drowsy, eyestrain, fall, posture, sitting, stress


def body(**values):
    base = {"face": True, "eyes_closed_s": 0.0, "still_s": 0.0, "perclos": 0.0, "yawns": 0, "long_closures": 0,
            "blink_rate": 15.0, "gaze_on": 0.0, "away_hold_s": 0.0, "brow": 0.0, "press": 0.0, "pitch": 0.0}
    base.update(values)
    return base


def kinds(signals):
    return [signal.kind for signal in signals]


def pose(nose_y=0.30, shoulder_y=0.55, left_x=0.35, right_x=0.65, tilt_dy=0.0, visible=True, hips=None):
    points = {"nose": [0.5, nose_y, 0.99], "l_shoulder": [left_x, shoulder_y - tilt_dy, 0.99], "r_shoulder": [right_x, shoulder_y + tilt_dy, 0.99]}
    if hips is not None:
        points["l_hip"] = [0.4, hips, 0.9]
        points["r_hip"] = [0.6, hips, 0.9]
    return {"visible": visible, "points": points if visible else {}}


class AsleepTests(unittest.TestCase):
    def test_alarm_only_when_armed(self):
        check = asleep.Check()
        self.assertEqual(check.body(body(eyes_closed_s=40, still_s=30), 100.0), [])
        check.armed = True
        self.assertEqual(kinds(check.body(body(eyes_closed_s=40, still_s=30), 101.0)), ["alarm"])

    def test_looking_down_at_a_phone_is_not_sleep(self):
        check = asleep.Check()
        check.armed = True
        self.assertEqual(check.body(body(eyes_closed_s=45, still_s=3), 100.0), [])

    def test_head_on_the_desk_keeps_the_alarm_going(self):
        check = asleep.Check()
        check.armed = True
        self.assertEqual(kinds(check.body(body(face=False, eyes_closed_s=35, still_s=0), 100.0)), ["alarm"])

    def test_clears_after_two_seconds_of_open_eyes(self):
        check = asleep.Check()
        check.armed = True
        check.body(body(eyes_closed_s=31, still_s=20), 100.0)
        self.assertEqual(check.body(body(eyes_closed_s=0), 101.0), [])
        self.assertEqual(kinds(check.body(body(eyes_closed_s=0), 103.5)), ["alarm_clear"])


class SittingTests(unittest.TestCase):
    def test_nudges_after_fifty_minutes(self):
        check = sitting.Check()
        signals = []
        for second in range(0, 50 * 60 + 2, 10):
            signals += check.body(body(), float(second))
        self.assertEqual(kinds(signals), ["nudge"])

    def test_a_short_gap_is_not_a_break_but_a_long_one_is(self):
        check = sitting.Check()
        for second in range(0, 1510, 10):
            check.body(body(), float(second))
        check.absent(1600.0)
        check.body(body(), 1650.0)  # 150 s away: still the same sitting
        self.assertGreaterEqual(check.sitting_s(1650.0), 1650.0)
        check.absent(1700.0)
        check.body(body(), 1900.0)  # 200 s away: a real break
        self.assertLess(check.sitting_s(1900.0), 5.0)


class PostureTests(unittest.TestCase):
    def test_no_nudge_before_learning_upright(self):
        check = posture.Check()
        signals = []
        for second in range(0, 400, 2):
            signals += check.pose(pose(nose_y=0.48), float(second))
        self.assertEqual(signals, [])

    def test_slouching_for_two_minutes_nudges(self):
        check = posture.Check()
        for second in range(0, 12):
            check.pose(pose(), float(second))
        self.assertTrue(check.learn(12.0))
        signals = []
        for second in range(20, 200, 2):
            signals += check.pose(pose(nose_y=0.42), float(second))  # neck ratio well under 85%
        self.assertEqual(kinds(signals), ["nudge"])

    def test_upright_sitting_never_nudges(self):
        check = posture.Check()
        for second in range(0, 12):
            check.pose(pose(), float(second))
        check.learn(12.0)
        signals = []
        for second in range(20, 400, 2):
            signals += check.pose(pose(nose_y=0.31), float(second))
        self.assertEqual(signals, [])

    def test_learning_needs_a_visible_upper_body(self):
        check = posture.Check()
        self.assertFalse(check.learn(5.0))


class FallTests(unittest.TestCase):
    def test_fast_drop_then_still_on_the_floor(self):
        check = fall.Check()
        signals = []
        t = 0.0
        for _ in range(10):
            signals += check.pose(pose(shoulder_y=0.45, nose_y=0.25), t)
            t += 0.5
        signals += check.pose(pose(shoulder_y=0.85, nose_y=0.80), t)  # 0.4 drop in half a second
        for _ in range(25):
            t += 0.5
            signals += check.pose(pose(shoulder_y=0.86, nose_y=0.81), t)
        self.assertEqual(kinds(signals), ["fall"])

    def test_sitting_down_quickly_at_the_desk_is_not_a_fall(self):
        # A desk webcam sees a seated person low in the frame. Dropping into the chair is fast,
        # then still, but the face stays in view: nobody on the floor looks into the webcam.
        check = fall.Check()
        signals = []
        t = 0.0
        for _ in range(6):
            signals += check.pose(pose(shoulder_y=0.50, nose_y=0.30), t)
            t += 0.5
        signals += check.pose(pose(shoulder_y=0.92, nose_y=0.70), t)
        for _ in range(40):
            t += 0.5
            signals += check.pose(pose(shoulder_y=0.92, nose_y=0.70), t)
            if t == int(t):
                signals += check.body(body(face=True), t)
        self.assertEqual(signals, [])

    def test_sitting_down_slowly_is_not_a_fall(self):
        check = fall.Check()
        signals = []
        t = 0.0
        y = 0.40
        while y < 0.85:
            signals += check.pose(pose(shoulder_y=y, nose_y=y - 0.2), t)
            y += 0.02
            t += 0.5
        for _ in range(30):
            t += 0.5
            signals += check.pose(pose(shoulder_y=0.85, nose_y=0.65), t)
        self.assertEqual(signals, [])

    def test_bending_to_pick_something_up_and_returning(self):
        check = fall.Check()
        signals = []
        t = 0.0
        for _ in range(5):
            signals += check.pose(pose(shoulder_y=0.45, nose_y=0.25), t)
            t += 0.5
        for _ in range(8):  # gone below the frame for four seconds
            signals += check.pose(pose(visible=False), t)
            t += 0.5
        for _ in range(30):
            signals += check.pose(pose(shoulder_y=0.45, nose_y=0.25), t)
            t += 0.5
        self.assertEqual(signals, [])

    def test_dropping_out_of_view_and_staying_gone(self):
        check = fall.Check()
        t = 0.0
        for _ in range(5):
            check.pose(pose(shoulder_y=0.50, nose_y=0.30), t)
            t += 0.5
        check.pose(pose(shoulder_y=0.80, nose_y=0.65), t)
        signals = []
        for _ in range(25):
            t += 0.5
            signals += check.pose(pose(visible=False), t)
            signals += check.body(body(face=False), t)
        self.assertEqual(kinds(signals), ["fall"])


class OtherChecksTests(unittest.TestCase):
    def test_eye_strain_after_twenty_minutes_on_screen(self):
        check = eyestrain.Check()
        signals = []
        for second in range(0, 20 * 60 + 5, 5):
            signals += check.body(body(gaze_on=0.95), float(second))
        self.assertEqual(kinds(signals), ["nudge"])

    def test_eye_strain_resets_after_looking_away(self):
        check = eyestrain.Check()
        signals = []
        for second in range(0, 20 * 60 + 5, 5):
            looking_away = 600 <= second < 625
            signals += check.body(body(gaze_on=0.2 if looking_away else 0.95, away_hold_s=25 if second == 620 else 0), float(second))
        self.assertEqual(signals, [])

    def test_drowsy_needs_three_minutes(self):
        check = drowsy.Check()
        self.assertEqual(check.body(body(perclos=0.3), 0.0), [])
        signals = []
        for second in range(5, 200, 5):
            signals += check.body(body(perclos=0.3), float(second))
        self.assertEqual(kinds(signals), ["nudge"])

    def test_tired_mood_counts_as_drowsy(self):
        check = drowsy.Check()
        check.mood("tired", 0.0)
        signals = []
        for second in range(5, 200, 5):
            signals += check.body(body(), float(second))
        self.assertEqual(kinds(signals), ["nudge"])

    def test_stress_after_ten_minutes(self):
        check = stress.Check()
        check.mood("stressed", 0.0)
        signals = []
        for second in range(10, 620, 10):
            signals += check.body(body(), float(second))
        self.assertEqual(kinds(signals), ["nudge"])

    def test_air_nudges_only_when_unhealthy(self):
        check = air.Check()
        self.assertEqual(check.air(90, 0.0), [])
        signals = check.air(165, 10.0)
        self.assertEqual(kinds(signals), ["nudge"])
        self.assertIn("165", signals[0].text)
        self.assertEqual(check.air(None, 20.0), [])
