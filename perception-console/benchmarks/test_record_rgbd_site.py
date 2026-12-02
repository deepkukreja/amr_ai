import unittest

import numpy as np

from record_rgbd_site import background_pixels, repeated_samples


class RecordedSiteTest(unittest.TestCase):
    def test_requires_distinct_frames_spanning_half_a_second(self):
        points = np.array([[0.01, 0, -2], [0.02, 0, -2], [0.03, 0, -2], [0.04, 0, -2],
                           [1.01, 0, 1], [1.02, 0, 1], [1.03, 0, 1]])
        colors = np.arange(21).reshape(7, 3)
        samples = repeated_samples(points, colors, np.array([0, 0, 200, 570, 0, 200, 340]))
        self.assertEqual(len(samples), 1)
        xyz, rgb = samples[0][:3], samples[0][3:]
        source = [index for index in range(4) if np.allclose(points[index], xyz)]
        self.assertEqual(len(source), 1)
        np.testing.assert_array_equal(rgb, colors[source[0]])

    def test_excludes_padded_person_rectangles_from_color_and_depth(self):
        u = np.array([0, 12, 24, 36])
        v = np.array([0, 12, 24, 36])
        mask = background_pixels(u, v, [{"xyxy": [18, 18, 27, 27]}])
        np.testing.assert_array_equal(mask, [True, False, False, True])


if __name__ == "__main__":
    unittest.main()
