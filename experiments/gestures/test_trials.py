import random
import unittest

import backend_path  # noqa: F401
from app.perception.gestures import Event
from trials import PRACTICE, Logged, Trial, practice_trials, report, score_trial, summarise


def logged(kind, t, began=0.0, lag=0.0, **detail):
    return Logged(Event(kind, t, {"began": began, **detail}), frame_t=t, sent_t=t + lag)


class ScoreTests(unittest.TestCase):
    def test_recognised_with_latency(self):
        log = [Logged(Event("next", 1.2, {"began": 1.0}), frame_t=1.2, sent_t=1.25)]
        r = score_trial(Trial("swipe for next", ["next"]), log, start=0.0)
        self.assertTrue(r["recognised"]); self.assertAlmostEqual(r["latency_s"], 0.05); self.assertAlmostEqual(r["gesture_s"], 0.2)
        self.assertEqual(r["group"], "swipe")

    def test_wrong_gesture_is_not_recognised_and_is_a_misfire(self):
        r = score_trial(Trial("next", ["next"]), [Logged(Event("previous", 1, {"began": 0.8}), 1, 1.01)], 0.0)
        self.assertFalse(r["recognised"]); self.assertEqual(r["misfires"], 1)
        self.assertIsNone(r["latency_s"])

    def test_point_events_are_ignored(self):
        log = [Logged(Event(k, t, {"began": 0}), t, t) for k, t in (("taskview_open", 1), ("point", 1.1), ("pick", 1.5))]
        r = score_trial(Trial("switch", ["taskview_open", "pick"]), log, 0.0)
        self.assertTrue(r["recognised"]); self.assertEqual(r["misfires"], 0); self.assertEqual(r["group"], "window")

    def test_event_after_timeout_does_not_count(self):
        r = score_trial(Trial("next", ["next"], timeout_s=6.0), [Logged(Event("next", 7.0, {"began": 6.8}), 7.0, 7.0)], 0.0)
        self.assertFalse(r["recognised"])

    def test_event_before_start_does_not_count(self):
        r = score_trial(Trial("next", ["next"]), [logged("next", 4.0)], start=5.0)
        self.assertFalse(r["recognised"]); self.assertEqual(r["misfires"], 0)

    def test_volume_needs_all_three_steps(self):
        trial = Trial("volume up 3", ["volume_up"] * 3)
        self.assertFalse(score_trial(trial, [logged("volume_up", 1), logged("volume_up", 1.2)], 0.0)["recognised"])
        three = [logged("volume_up", t, lag=0.02) for t in (1, 1.2, 1.4)]
        r = score_trial(trial, three, 0.0)
        self.assertTrue(r["recognised"]); self.assertEqual(r["group"], "volume"); self.assertAlmostEqual(r["latency_s"], 0.02)

    def test_extra_step_is_a_misfire(self):
        four = [logged("volume_up", t) for t in (1, 1.2, 1.4, 1.6)]
        r = score_trial(Trial("volume up 3", ["volume_up"] * 3), four, 0.0)
        self.assertTrue(r["recognised"]); self.assertEqual(r["misfires"], 1)


class PracticeTests(unittest.TestCase):
    def test_practice_set(self):
        counts = {}
        for trial in PRACTICE:
            counts[tuple(trial.expect)] = counts.get(tuple(trial.expect), 0) + 1
        self.assertEqual(counts, {("next",): 10, ("previous",): 10, ("volume_up",) * 3: 5, ("volume_down",) * 3: 5,
                                  ("taskview_open", "pick"): 10, ("taskview_open", "cancel"): 5})

    def test_practice_trials_are_shuffled_copies(self):
        trials = practice_trials(random.Random(1))
        self.assertEqual(sorted(t.prompt for t in trials), sorted(t.prompt for t in PRACTICE))
        self.assertNotEqual([t.prompt for t in trials], [t.prompt for t in PRACTICE])


class SummaryTests(unittest.TestCase):
    def test_watch_rate_counts_a_volume_run_once(self):
        events = [Event("volume_up", t, {"began": 0}) for t in (10, 10.1, 10.2)] + [Event("next", 600, {"began": 599.8})]
        s = summarise([], {"seconds": 1800, "events": events})
        self.assertEqual(s["watch"]["per_hour"], 4.0)       # 2 triggers in half an hour
        self.assertIn("FAIL", report(s))                    # target is ≤ 1 per hour

    def test_watch_counts_a_window_switch_once(self):
        events = [Event(k, t, {"began": 0}) for k, t in (("taskview_open", 5), ("point", 5.1), ("cancel", 5.5))]
        s = summarise([], {"seconds": 3600, "events": events})
        self.assertEqual(s["watch"]["per_hour"], 1.0)
        self.assertEqual(s["watch"]["by_kind"], {"taskview_open": 1})
        self.assertIn("PASS", report(s))

    def test_practice_rates_and_targets(self):
        good = {"group": "swipe", "recognised": True, "misfires": 0, "gesture_s": 0.2, "latency_s": 0.05}
        bad = {**good, "recognised": False, "latency_s": None, "gesture_s": None}
        s = summarise([good] * 8 + [bad] * 2, None)
        self.assertAlmostEqual(s["groups"]["swipe"]["recognised"], 0.8)
        self.assertFalse(s["groups"]["swipe"]["pass_recognised"])
        self.assertTrue(s["groups"]["swipe"]["pass_latency"])
        text = report(s)
        self.assertIn("swipe", text); self.assertIn("FAIL", text)

    def test_window_latency_target_is_half_a_second(self):
        r = {"group": "window", "recognised": True, "misfires": 0, "gesture_s": 0.8, "latency_s": 0.4}
        s = summarise([r] * 10, None)
        self.assertTrue(s["groups"]["window"]["pass_latency"])
        s = summarise([{**r, "group": "volume"}] * 10, None)
        self.assertFalse(s["groups"]["volume"]["pass_latency"])


if __name__ == "__main__":
    unittest.main()


class RoundThreeTests(unittest.TestCase):
    def test_window_trials_get_twelve_seconds(self):
        for trial in PRACTICE:
            want = 12.0 if trial.expect[0] == "taskview_open" else 6.0
            self.assertEqual(trial.timeout_s, want, trial.prompt)

    def test_only_one_group(self):
        trials = practice_trials(random.Random(2), only="window")
        self.assertEqual(len(trials), 15)
        self.assertTrue(all(t.expect[0] == "taskview_open" for t in trials))
