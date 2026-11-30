import unittest

from export_slam_replay import NS_PER_MS, bounded_odometry


class RecordedTransformTest(unittest.TestCase):
    def test_rejects_extrapolation_and_interpolation_through_a_gap(self):
        stamps = [value * NS_PER_MS for value in (100, 150, 350, 410)]
        for value in (100, 125, 150, 350, 400, 410):
            with self.subTest(stamp_ms=value):
                self.assertTrue(bounded_odometry(stamps, value * NS_PER_MS))
        for value in (99, 151, 250, 349, 411):
            with self.subTest(stamp_ms=value):
                self.assertFalse(bounded_odometry(stamps, value * NS_PER_MS))


if __name__ == "__main__":
    unittest.main()
