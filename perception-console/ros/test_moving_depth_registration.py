import unittest
from types import SimpleNamespace as NS

import numpy as np

from moving_depth_metrics import interpolate_truth, map_to_world, wall_offsets
from shadow_mapping_tf import odom_transforms


class MovingDepthRegistrationTest(unittest.TestCase):
    def test_truth_requires_a_bracket_and_interpolates_across_yaw_wrap(self):
        samples = [(100_000_000, 0, 1, 3.1, .1, .2), (140_000_000, 1, 2, -3.1, .3, .4)]
        self.assertIsNone(interpolate_truth(samples, 99_000_000))
        self.assertIsNone(interpolate_truth([samples[0], (400_000_000, *samples[1][1:])], 120_000_000))
        x, y, yaw, speed, turn = interpolate_truth(samples, 120_000_000)
        np.testing.assert_allclose([x, y, abs(yaw), speed, turn], [.5, 1.5, np.pi, .2, .3])

    def test_landmark_keeps_its_metric_location_under_a_map_origin_and_heading_change(self):
        world = map_to_world(np.array([[0, 0, .5], [0, 1, .5]]), (0, 0, np.pi / 2), (1, 2, 0))
        np.testing.assert_allclose(world, [[1, 2, .5], [2, 2, .5]], atol=1e-10)
        np.testing.assert_allclose(wall_offsets(world, (2.05, 0, 4, .2, 2)), [-.05])

    def test_mapping_stream_excludes_control_map_transform(self):
        odom = NS(header=NS(frame_id="odom"), child_frame_id="base_footprint")
        control = NS(header=NS(frame_id="map"), child_frame_id="odom")
        extra = NS(header=NS(frame_id="other"), child_frame_id="base_footprint")
        self.assertEqual(odom_transforms(NS(transforms=[control, odom, extra])), [odom])
