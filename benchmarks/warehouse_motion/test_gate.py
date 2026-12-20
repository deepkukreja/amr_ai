import unittest
import numpy as np

from gate import evaluate, report, Freshness


class Geometry(unittest.TestCase):
    def setUp(self):
        self.a = np.linspace(-0.59, 0.59, 119)
        self.d = np.full((100, 160), 6.)
        self.r = 6 / np.cos(self.a)
        self.stamps = [1000000000] * 3

    def check(self, expected):
        result = evaluate(self.d, self.r, self.a, 110., self.stamps, 1000000000)
        self.assertEqual(result["state"], expected, result)
        return result

    def test_empty_and_missing(self):
        self.check("no_support")
        self.d[:] = np.nan
        self.check("unverified")

    def test_conflict_and_freeze(self):
        self.r[45:74] /= 3
        self.check("unverified")
        self.d[:, 64:97] = 2
        hit = self.check("occupied")
        self.assertAlmostEqual(hit["x_m"], 2.)
        self.stamps[1] -= 1
        self.check("unverified")
        self.stamps = [200000000] * 3
        self.check("unverified")

    def test_depth_only_and_missing_scan(self):
        self.d[:, 64:97] = 2
        self.check("unverified")
        self.r[:] = np.nan
        self.check("unverified")

    def test_off_axis(self):
        self.d[:, :24] = 2
        self.r[self.a > .47] /= 3
        self.check("no_support")

    def test_unsupported_guess(self):
        guess = dict(object_class="box", color="brown", id="X")
        for state in ("unverified", "no_support"):
            self.assertIsNone(report({"state": state}, guess, [], [])["object_class"])
        self.assertEqual(report({"state":"occupied","u":[60,90],"v":50}, guess, [], [])["object_class"],
                         "unknown obstruction")

    def test_missing_clock_values(self):
        for stamps, now in ((None, 1), (self.stamps, None), (self.stamps, 1)):
            result = evaluate(self.d, self.r, self.a, 110., stamps, now)
            self.assertEqual(result["state"], "unverified")

    def test_stale_and_superseded(self):
        guard = Freshness()
        self.assertTrue(guard.accept("a", 30, 100))
        self.assertFalse(guard.accept("a", 30, 101))
        self.assertFalse(guard.accept("b", 29, 102))
        self.assertTrue(guard.current("a", 30, 250000100))
        self.assertFalse(guard.current("a", 30, 250000101))
        self.assertTrue(guard.accept("b", 31, 110))
        self.assertFalse(guard.current("a", 30, 111))

    def test_neighbour(self):
        g = {"state":"occupied","u":[60,90],"v":50}
        guess = dict(object_class="box", id="X")
        b = [dict(label="box", score=.8, xyxy=[50,10,100,90])]
        line = [dict(text="X",confidence=.99,polygon=[[120,50],[140,50],[140,60],[120,60]])]
        self.assertIsNone(report(g, guess, b, line)["id"])
        self.assertEqual(report(g, guess, b+b, line)["object_class"], "unknown obstruction")


if __name__ == "__main__":
    unittest.main()
