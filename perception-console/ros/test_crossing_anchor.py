import unittest

import numpy as np

from crossing_anchor import jacket_mask
from mask_geometry import measured_mask_point


class CrossingAnchorTest(unittest.TestCase):
    def test_tracks_bounded_foreground_and_ignores_disconnected_color(self):
        rgb = np.zeros((30, 40, 3), np.uint8)
        rgb[7:23, 10:26] = [210, 100, 25]
        rgb[2, 2] = [210, 100, 25]
        mask = jacket_mask(rgb)
        self.assertEqual(int(mask.sum()), 256)
        depth = np.full(mask.shape, 6000)
        depth[mask] = 2200
        k = np.array([[100, 0, 20], [0, 100, 15], [0, 0, 1]])
        point = measured_mask_point(depth, mask, k)
        self.assertAlmostEqual(point[2], 2.2)
        self.assertLess(np.linalg.norm(point[:2]), 0.1)
        depth[mask] = 0
        self.assertIsNone(measured_mask_point(depth, mask, k))


if __name__ == "__main__":
    unittest.main()
