import unittest

import support  # noqa: F401
from fake_hands import blend, bunch, fist, open_hand, pinch
from app.perception.hand_shapes import Hand, centre, is_bunch, is_open, is_pinch, largest, size


class ShapeTests(unittest.TestCase):
    def test_each_fake_reads_as_itself_only(self):
        for make, want in ((open_hand, "open"), (bunch, "bunch"), (pinch, "pinch"), (fist, None)):
            for scale in (0.12, 0.25, 0.4):               # distance from camera must not matter
                hand = make(0.5, 0.5, scale)
                got = [n for n, f in (("open", is_open), ("bunch", is_bunch), ("pinch", is_pinch)) if f(hand)]
                self.assertEqual(got, [want] if want else [], (make.__name__, scale))

    def test_from_raw_mirrors_x(self):
        raw = [(0.2, 0.3)] * 21
        self.assertEqual(Hand.from_raw(raw).points[0], (0.8, 0.3))

    def test_size_is_wrist_to_middle_knuckle(self):
        self.assertAlmostEqual(size(open_hand(0.5, 0.5, 0.25)), 0.25)

    def test_centre_is_mean_of_fingertips(self):
        x, y = centre(bunch(0.4, 0.3, 0.2))
        self.assertAlmostEqual(x, 0.4, delta=0.02)
        self.assertAlmostEqual(y, 0.3 + 0.2 - 1.6 * 0.2, delta=0.02)

    def test_largest_picks_the_biggest_hand(self):
        small, big = open_hand(0.3, 0.5, 0.1), open_hand(0.7, 0.5, 0.3)
        self.assertIs(largest([small, big]), big)
        self.assertIsNone(largest([]))

    def test_bunch_and_pinch_never_both(self):     # Review Focus: window gesture vs volume
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):      # pinch morphing into bunch
            hand = blend(pinch(0.5, 0.5, 0.25), bunch(0.5, 0.5, 0.25), t)
            self.assertFalse(is_bunch(hand) and is_pinch(hand), t)

    def test_open_and_bunch_never_both(self):
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            hand = blend(open_hand(0.5, 0.5, 0.25), bunch(0.5, 0.5, 0.25), t)
            self.assertFalse(is_open(hand) and is_bunch(hand), t)


if __name__ == "__main__":
    unittest.main()


class LooserBunchTests(unittest.TestCase):
    def test_loose_bunch_still_counts(self):              # live near-misses sat at 0.30-0.37 hand sizes
        loose = blend(bunch(0.5, 0.5, 0.25), open_hand(0.5, 0.5, 0.25), 0.22)   # 0.335 hand sizes apart
        self.assertTrue(is_bunch(loose))
        self.assertFalse(is_open(loose) or is_pinch(loose))
