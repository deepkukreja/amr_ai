from types import SimpleNamespace
import unittest

import numpy as np

from depth_registration import optical_points


class DepthRegistrationTest(unittest.TestCase):
    def test_projects_valid_millimetres_and_omits_unknown_pixels(self):
        image = SimpleNamespace(encoding="16UC1", width=2, height=2, step=4, is_bigendian=False,
                                data=np.array([[0, 2000], [1000, 0]], dtype="<u2").tobytes())
        info = SimpleNamespace(width=2, height=2, binning_x=0, binning_y=0,
                               roi=SimpleNamespace(width=0, height=0),
                               k=[2, 0, 0, 0, 2, 0, 0, 0, 1], d=[])
        np.testing.assert_allclose(optical_points(image, info), [[1, 0, 2], [0, .5, 1]])

    def test_rejects_wrong_size_distortion_or_invalid_range(self):
        image = SimpleNamespace(encoding="32FC1", width=2, height=1, step=8, is_bigendian=False,
                                data=np.array([[np.nan, np.inf]], dtype="<f4").tobytes())
        info = SimpleNamespace(width=2, height=1, binning_x=0, binning_y=0,
                               roi=SimpleNamespace(width=0, height=0),
                               k=[2, 0, 0, 0, 2, 0, 0, 0, 1], d=[])
        self.assertIsNone(optical_points(image, info))
        image.data = np.array([[1, 2]], dtype="<f4").tobytes()
        self.assertEqual(optical_points(image, info).shape, (2, 3))
        info.d = [.2, 0, 0, 0, 0]
        self.assertIsNone(optical_points(image, info))
        info.d, info.width = [], 3
        self.assertIsNone(optical_points(image, info))
