import unittest

import numpy as np

from temporal_obstruction import MarkerConfirmation, make_surface_patch, measure_surface


K = np.array([[100.0, 0, 80.0], [0, 100.0, 50.0], [0, 0, 1.0]])
IDENTITY = np.eye(4)


class MarkerConfirmationTest(unittest.TestCase):
    def test_three_consecutive_samples_confirm_only_the_current_marker(self):
        gate = MarkerConfirmation(max_gap=200)
        key = ("site-a", "event-5", "track-7", "camera-front")
        base = {"state": "measured", "pixels": [[30, 35], [32, 36], [34, 37]]}
        for index in (1, 2):
            self.assertEqual(gate.observe(index, index * 200, key, base)["state"], "tentative")
        latest = {"state": "measured", "pixels": [[20, 25], [22, 26], [24, 27]]}
        result = gate.observe(3, 600, key, latest)
        self.assertEqual(result["state"], "confirmed")
        self.assertEqual(result["pixels"], latest["pixels"])

    def test_occlusion_clears_only_the_marker_and_recovery_needs_fresh_support(self):
        gate = MarkerConfirmation(max_gap=200)
        raw = {"state": "measured", "pixels": [[7, 7], [8, 8], [9, 9]]}
        for index in (1, 2, 3):
            gate.observe(index, index * 200, "same-track", raw)
        withheld = gate.observe(4, 800, "same-track", {"state": "occluded"})
        self.assertEqual(withheld, {"state": "occluded", "streak": 0})
        self.assertEqual(gate.observe(5, 1000, "same-track", raw)["state"], "tentative")
        self.assertEqual(gate.observe(6, 1200, "same-track", raw)["state"], "tentative")
        self.assertEqual(gate.observe(7, 1400, "same-track", raw)["state"], "confirmed")

    def test_different_identity_and_gaps_cannot_accumulate_evidence(self):
        gate = MarkerConfirmation(max_gap=200)
        raw = {"state": "measured", "pixels": [[9, 7], [9, 8], [9, 9]]}
        gate.observe(1, 200, "box", raw)
        gate.observe(2, 400, "box", raw)
        self.assertEqual(gate.observe(3, 600, "nearby-person", raw)["streak"], 1)
        self.assertEqual(gate.observe(5, 1000, "nearby-person", raw)["streak"], 1)
        self.assertEqual(gate.observe(6, 1600, "nearby-person", raw)["streak"], 1)
        with self.assertRaises(ValueError):
            gate.observe(7, 1600, "nearby-person", raw)


class SurfaceProjectionTest(unittest.TestCase):
    def setUp(self):
        depth = np.full((100, 160), 3000, dtype=np.uint16)
        depth[26:75, 56:105] = 2000
        self.depth = depth
        self.points = make_surface_patch(depth, IDENTITY, K, (80, 50))

    def test_pose_compensation_moves_the_marker_to_the_new_pixels(self):
        pose = np.eye(4)
        pose[0, 3] = 0.48
        shifted = np.full_like(self.depth, 3000)
        shifted[:, :136] = self.depth[:, 24:]
        measured = measure_surface(self.points, pose, K, shifted)
        self.assertEqual(measured["state"], "measured")
        self.assertAlmostEqual(np.median(np.asarray(measured["pixels"])[:, 0]), 56.0)
        self.assertFalse(measure_surface(self.points, IDENTITY, K, shifted)["state"] == "measured")

    def test_closer_replacement_is_not_the_same_surface(self):
        closer = self.depth.copy()
        closer[28:73, 58:103] = 1100
        result = measure_surface(self.points, IDENTITY, K, closer)
        self.assertEqual(result["state"], "occluded")
        self.assertNotIn("pixels", result)

    def test_missing_depth_or_pose_cannot_produce_a_marker(self):
        self.assertEqual(measure_surface(self.points, None, K, self.depth)["state"], "missing_pose")
        self.assertEqual(measure_surface(self.points, IDENTITY, K, None)["state"], "missing_depth")
        invalid = np.zeros_like(self.depth)
        self.assertEqual(measure_surface(self.points, IDENTITY, K, invalid)["state"], "no_agreement")


if __name__ == "__main__":
    unittest.main()
