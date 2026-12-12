import unittest

import numpy as np

from obstruction_tracks import ObstructionReplay


STRAIGHT = [[0, 0], [5, 0]]
DETOUR = [[0, 0], [1, -1], [5, -1]]
CAMERA = "front_optical"
K = [[270, 0, 240], [0, 270, 144], [0, 0, 1]]


def surface(x, y):
    return [[x, y + dy, z] for dy in (-0.1, 0.0, 0.1) for z in (0.65, 0.8, 0.95)]


def frame(stamp, returns, path=STRAIGHT, camera=True):
    return {
        "session": "two-objects", "clock": "FIXTURE", "frame": "map", "stampMs": stamp,
        "pose": {"x": 0, "y": 0, "yaw": 0, "stampMs": stamp},
        "plan": {"frame": "map", "stampMs": stamp, "points": path},
        "cloud": {"frame": "map", "stampMs": stamp, "points": returns} if returns is not None else None,
        "camera": {"frame": CAMERA, "stampMs": stamp, "width": 480, "height": 288} if camera else None,
    }


class ObstructionTrackTest(unittest.TestCase):
    def setUp(self):
        self.observer = ObstructionReplay(K, CAMERA, (0.25, 0, 0.92))
        self.box = surface(2.5, 0.02)
        self.nearer_distractor = surface(1.6, 0.78)

    def test_uses_path_overlap_and_projects_a_group_of_returns(self):
        found = self.observer.observe(frame(1000, self.nearer_distractor + self.box))
        self.assertEqual(found["state"], "matched")
        self.assertAlmostEqual(found["candidates"][0]["center_m"][0], 2.5)
        self.assertEqual(found["camera"]["state"], "projected")
        u0, _, u1, _ = found["camera"]["bounds_px"]
        self.assertLess(u0, 240)
        self.assertGreater(u1, 240)

    def test_surround_projection_follows_routes_in_all_four_directions(self):
        axes = {"front": (1, 0), "left": (0, 1), "rear": (-1, 0), "right": (0, -1)}

        def optical(x, y):
            def transform(points):
                return np.column_stack((y * points[:, 0] - x * points[:, 1], 0.92 - points[:, 2],
                                        x * points[:, 0] + y * points[:, 1] - 0.25))
            return transform

        for name, (x, y) in axes.items():
            with self.subTest(name=name):
                sample = frame(1000, surface(2 * x, 2 * y), [[0, 0], [3 * x, 3 * y]])
                views = [({**sample["camera"], "frame": key}, np.asarray(K), optical(*axis))
                         for key, axis in axes.items()]
                result = ObstructionReplay(K, CAMERA, (0.25, 0, 0.92)).observe(sample, views)
                self.assertEqual(result["camera"]["frame"], name)

    def test_a_replan_keeps_the_original_event_and_track(self):
        before = self.observer.observe(frame(1000, self.box))
        after = self.observer.observe(frame(1200, self.box, DETOUR))
        self.assertEqual((after["event_id"], after["track_ids"]), (before["event_id"], before["track_ids"]))
        self.assertEqual(after["path_stamp_ms"], 1000)

    def test_two_distinct_groups_can_block_the_same_route(self):
        found = self.observer.observe(frame(1000, surface(1.6, 0.08) + self.box))
        self.assertEqual(found["state"], "ambiguous")
        self.assertEqual(len(found["track_ids"]), 2)
        self.assertEqual(found["camera"], {"state": "ambiguous"})

    def test_dropped_stale_and_wrong_stream_images_keep_the_geometry(self):
        before = self.observer.observe(frame(1000, self.box))
        for stamp, camera in [(1200, None), (1400, {"frame": CAMERA, "stampMs": 1200}),
                              (1600, {"frame": "rear_optical", "stampMs": 1600})]:
            step = frame(stamp, self.box)
            step["camera"] = camera
            found = self.observer.observe(step)
            self.assertEqual(found["state"], "matched")
            self.assertEqual(found["track_ids"], before["track_ids"])
            self.assertEqual(found["camera"], {"state": "unavailable"})

    def test_range_loss_expires_only_the_observation_before_a_new_event(self):
        before = self.observer.observe(frame(1000, self.box))
        gap = self.observer.observe(frame(1200, None))
        self.assertEqual(gap["state"], "unavailable")
        self.assertEqual(gap["event_id"], before["event_id"])
        old = self.observer.observe(frame(1800, None))
        self.assertIsNone(old["event_id"])
        after = self.observer.observe(frame(2000, self.box))
        self.assertNotEqual(after["event_id"], before["event_id"])
        self.assertNotEqual(after["track_ids"], before["track_ids"])

    def test_an_unrelated_group_cannot_inherit_a_lost_track(self):
        before = self.observer.observe(frame(1000, self.box))
        after = self.observer.observe(frame(1200, surface(1.6, 0)))
        self.assertEqual(after["state"], "unavailable")
        self.assertEqual(after["event_id"], before["event_id"])
        self.assertEqual(after["track_ids"], [])

    def test_mismatched_range_frame_and_repeated_stamp_are_rejected(self):
        step = frame(1000, self.box)
        step["cloud"]["frame"] = "different_map"
        self.assertEqual(self.observer.observe(step)["state"], "unavailable")
        with self.assertRaises(ValueError):
            self.observer.observe(frame(1000, self.box))

    def test_association_abstains_when_two_old_tracks_compete_for_one_new_group(self):
        self.observer.observe(frame(1000, surface(2.0, 0.0) + surface(2.0, 0.50)))
        after = self.observer.observe(frame(1200, surface(2.0, 0.25)))
        self.assertEqual(after["state"], "ambiguous")
        self.assertEqual(after["camera"], {"state": "ambiguous"})

    def test_nearer_returns_at_the_same_pixels_withhold_the_camera_marker(self):
        far = surface(2.5, 0.95)
        near = [[0.25 + (x - 0.25) / 2, y / 2, 0.92 + (z - 0.92) / 2] for x, y, z in far]
        result = self.observer.observe(frame(1000, near + far, [[0, 0], [2.1, -0.5], [2.5, 0.95]]))
        self.assertEqual(result["state"], "matched")
        self.assertEqual(result["camera"], {"state": "insufficient_support"})


if __name__ == "__main__":
    unittest.main()
