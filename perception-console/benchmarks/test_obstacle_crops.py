import unittest

import numpy as np

from obstacle_crops import nearest_anchor, project_crop


class ObstacleCropTest(unittest.TestCase):
    def setUp(self):
        self.depth = np.full((100, 160), 2000, dtype=np.uint16)
        self.k = np.array([[100, 0, 80], [0, 100, 50], [0, 0, 1]])
        self.key = ("capture", "front_optical", 62)

    def project(self, anchor=(0.0, 0.0, 2.0), depth_key=None, anchor_key=None):
        return project_crop(
            self.depth, self.k, anchor, self.key,
            depth_key if depth_key is not None else self.key,
            anchor_key if anchor_key is not None else self.key,
        )

    def test_crop_is_centred_on_the_calibrated_projection_and_clips_at_the_edge(self):
        result = self.project((1.5, -0.6, 2.0))
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["anchor_px"], [155, 20])
        self.assertEqual(result["bounds"], [127, 0, 160, 55])

    def test_other_capture_sample_or_optical_stream_has_no_crop(self):
        for key in (("capture", "front_optical", 61), ("other", "front_optical", 62),
                    ("capture", "rear_optical", 62)):
            self.assertEqual(self.project(anchor_key=key), {"status": "sample_mismatch"})
            self.assertEqual(self.project(depth_key=key), {"status": "sample_mismatch"})

    def test_depth_dropout_has_no_crop(self):
        self.depth[46:55, 76:85] = 0
        self.assertEqual(self.project(), {"status": "missing_depth"})

    def test_point_on_different_surface_has_no_crop(self):
        self.depth[46:55, 76:85] = 1200
        self.assertEqual(self.project(), {"status": "depth_disagreement"})

    def test_anchor_outside_image_or_behind_camera_has_no_crop(self):
        for anchor in ((2.0, 0.0, 2.0), (0.0, 0.0, -2.0), (0.0, float("nan"), 2.0)):
            self.assertEqual(self.project(anchor), {"status": "invalid_projection"})

    def test_calibration_must_be_available(self):
        self.k = None
        self.assertEqual(self.project(), {"status": "uncalibrated"})

    def test_a_faraway_cloud_point_does_not_substitute_for_the_selected_seed(self):
        self.assertIsNone(nearest_anchor([[0, 0, 2]], self.k, [115, 50]))
        np.testing.assert_array_equal(nearest_anchor([[0, 0, 2]], self.k, [80, 50]), [0, 0, 2])


if __name__ == "__main__":
    unittest.main()
