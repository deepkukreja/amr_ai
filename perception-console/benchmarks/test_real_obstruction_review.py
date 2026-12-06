import unittest

import numpy as np

from real_obstruction_review import select_measured_surface


def sample():
    return {
        "col": np.array([60.0, 62.0, 58.0, 64.0, 61.0, 63.0, 66.0, 160.0]),
        "row": np.array([50.0, 52.0, 52.0, 49.0, 50.0, 50.0, 51.0, 50.0]),
        "points": np.array([
            [8.0, 0.01, 0.7], [8.1, -0.04, 0.7], [8.0, 0.10, 0.7], [8.0, -0.07, 0.6],
            [13.0, 0.08, 0.7], [8.1, 0.01, 0.7], [8.1, 0.03, 0.7], [8.2, 0.08, 0.7],
        ]),
        "timestamp": np.array([999950, 980000, 970000, 975000, 985000, 830000, 1110000, 990000]),
    }


class MeasuredSurfaceTest(unittest.TestCase):
    def test_registered_local_surface_rejects_stale_outside_and_far_returns(self):
        result = select_measured_surface(sample(), (60, 50), (120, 90), 1000000)
        self.assertEqual(result["state"], "measured")
        self.assertEqual(result["pixels"], [[60.0, 50.0], [62.0, 52.0], [58.0, 52.0], [64.0, 49.0]])
        self.assertEqual(result["max_abs_skew_us"], 30000)

    def test_empty_or_unregistered_frame_withholds_evidence(self):
        cloud = sample()
        self.assertEqual(select_measured_surface(cloud, (6, 6), (120, 90), 1000000)["state"],
                         "no_nearby_return")
        self.assertEqual(select_measured_surface(cloud, (60, 50), (120, 90), 2000000)["state"],
                         "no_nearby_return")

    def test_two_pixels_or_repeated_coordinates_do_not_make_a_mark(self):
        cloud = sample()
        cloud["row"][:4] = [50, 50, 51, 51]
        cloud["col"][:4] = [60, 60, 61, 61]
        self.assertEqual(select_measured_surface(cloud, (60, 50), (120, 90), 1000000)["state"],
                         "insufficient_support")

    def test_nonfinite_returns_do_not_anchor_projection(self):
        cloud = sample()
        cloud["points"][0] = [np.nan, 0, 0]
        result = select_measured_surface(cloud, (60, 50), (120, 90), 1000000)
        self.assertEqual(result["state"], "measured")
        self.assertNotIn([60.0, 50.0], result["pixels"])


if __name__ == "__main__":
    unittest.main()
