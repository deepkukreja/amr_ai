import unittest

import numpy as np

from foreground_depth import cluster_depth, mask_depth, match_boxes
from rgbd_pose_registration import reprojection
from record_rgbd_world import mask_anchor


class ForegroundDepthTest(unittest.TestCase):
    def test_cluster_prefers_supported_foreground_and_ignores_sparse_near_depth(self):
        depth = np.full((50, 50), 4000, dtype=np.uint16)
        depth[20:30, 20:30] = 1500
        depth[11, 11] = 300
        self.assertEqual(cluster_depth(depth, (0, 0, 50, 50)), 1.5)

    def test_empty_or_unsupported_depth_abstains(self):
        depth = np.zeros((50, 50), dtype=np.uint16)
        self.assertIsNone(cluster_depth(depth, (0, 0, 50, 50)))
        self.assertIsNone(mask_depth(depth, np.ones_like(depth, dtype=bool)))
        depth[21:24, 21:24] = 1800
        self.assertIsNone(cluster_depth(depth, (0, 0, 50, 50)))
        self.assertIsNone(mask_depth(depth, np.ones_like(depth, dtype=bool)))

    def test_mask_samples_only_selected_interior_pixels(self):
        depth = np.full((40, 40), 3800, dtype=np.uint16)
        foreground = np.zeros_like(depth, dtype=bool)
        foreground[8:32, 10:30] = True
        depth[9:31, 11:29] = 1400
        self.assertAlmostEqual(mask_depth(depth, foreground, erode=True), 1.4)

    def test_each_mask_can_be_paired_to_at_most_one_detection(self):
        predictions = [
            {"xyxy": [1, 1, 15, 15], "score": 0.4},
            {"xyxy": [1, 1, 15, 15], "score": 0.9},
        ]
        self.assertEqual(match_boxes(predictions, [[1, 1, 15, 15]]), {1: 0})

    def test_static_depth_reprojects_only_with_the_correct_pose_direction(self):
        k = np.array([[10.0, 0, 30], [0, 10.0, 30], [0, 0, 1.0]])
        source = np.full((60, 60), 2.0)
        target = np.full((60, 60), 1.0)
        transform = np.eye(4)
        transform[2, 3] = -1.0
        self.assertGreater(reprojection(source, target, transform, k)[2], 0)
        self.assertEqual(reprojection(source, target, np.linalg.inv(transform), k)[2], 0)
        self.assertEqual(reprojection(source, np.zeros_like(target), transform, k)[1], 0)

    def test_mask_anchor_uses_nearby_observed_foreground_and_clears_when_depth_is_lost(self):
        k = np.array([[50.0, 0, 20], [0, 50.0, 20], [0, 0, 1.0]])
        depth = np.full((40, 40), 2800, dtype=np.uint16)
        mask = np.zeros_like(depth, dtype=bool)
        mask[10:25, 12:25] = True
        depth[mask] = 1400
        x, y, z = mask_anchor(depth, mask, (5, 5, 35, 35), k)
        u, v = round(x / z * 50 + 20), round(y / z * 50 + 20)
        self.assertAlmostEqual(z, 1.4)
        self.assertTrue(mask[v, u])
        depth[mask] = 0
        self.assertIsNone(mask_anchor(depth, mask, (5, 5, 35, 35), k))


if __name__ == "__main__":
    unittest.main()
