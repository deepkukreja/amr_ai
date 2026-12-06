import unittest

import numpy as np

from check_grounded_labels import Case, hit
from grounded_labels import choose_hint


KEY = ("session-a", "ROS_SIM", 74, 31, "front", 1200, "frame-hash")
SIZE = (120, 100)
RETURNS = [[68, 48], [72, 51], [75, 54], [70, 56], [79, 57]]
CART = {"label": "cart", "score": .57, "box": [58, 38, 90, 68]}
PERSON = {"label": "person", "score": .91, "box": [9, 8, 45, 96]}


class GroundedLabelTest(unittest.TestCase):
    def test_stronger_off_target_detection_cannot_name_the_obstruction(self):
        hint = choose_hint(KEY, {"key": KEY, "detections": [PERSON, CART]}, RETURNS, SIZE)
        self.assertEqual(hint["state"], "suggested")
        self.assertEqual(hint["label"], "cart")

    def test_late_or_mismatched_result_is_rejected(self):
        for index, mutation in ((0, "session-b"), (2, 75), (3, 30), (4, "rear"),
                                (5, 1199), (6, "different-image")):
            key = list(KEY)
            key[index] = mutation
            self.assertEqual(choose_hint(KEY, {"key": tuple(key), "detections": [CART]}, RETURNS, SIZE),
                             {"state": "unavailable"})

    def test_no_measured_support_means_no_hint(self):
        for returns in ([], [[68, 48]] * 3, [[-10, 25], [70, 140], [121, 50]]):
            self.assertEqual(choose_hint(KEY, {"key": KEY, "detections": [CART]}, returns, SIZE),
                             {"state": "unavailable"})

    def test_close_competing_labels_abstain(self):
        competing = {**CART, "label": "pallet", "score": .54}
        self.assertEqual(choose_hint(KEY, {"key": KEY, "detections": [CART, competing]}, RETURNS, SIZE),
                         {"state": "ambiguous"})

    def test_mask_must_cover_returns_and_agree_with_detection(self):
        mask = np.zeros((100, 120), dtype=bool)
        mask[40:65, 62:86] = True
        packet = {"key": KEY, "detections": [CART]}
        self.assertEqual(choose_hint(KEY, packet, RETURNS, SIZE, mask)["label"], "cart")
        mask[:] = False
        mask[8:85, 10:40] = True
        self.assertEqual(choose_hint(KEY, packet, RETURNS, SIZE, mask), {"state": "unavailable"})

    def test_mask_leaking_into_the_neighbor_rejects_an_overconfident_box(self):
        mask = np.zeros((100, 120), dtype=bool)
        mask[10:90, 10:90] = True
        packet = {"key": KEY, "detections": [CART]}
        self.assertEqual(choose_hint(KEY, packet, RETURNS, SIZE)["state"], "suggested")
        self.assertEqual(choose_hint(KEY, packet, RETURNS, SIZE, mask), {"state": "no_supported_label"})

    def test_invalid_or_unlocalized_predictions_are_ignored(self):
        malformed = [
            {**CART, "box": [0, 0, 120, 100]},
            {**CART, "box": [58, 30, float("inf"), 68]},
            {**CART, "score": .1},
            {**CART, "score": float("nan")},
            {**CART, "label": "unmapped"},
        ]
        self.assertEqual(choose_hint(KEY, {"key": KEY, "detections": malformed}, RETURNS, SIZE),
                         {"state": "no_supported_label"})

    def test_an_abstention_on_a_positive_reference_scores_as_a_miss(self):
        case = Case("cart", "fixture", None, "cart", CART["box"], KEY, RETURNS)
        for state in ("unavailable", "ambiguous", "no_supported_label"):
            self.assertFalse(hit(case, {"state": state}))
        self.assertTrue(hit(case, CART))


if __name__ == "__main__":
    unittest.main()
