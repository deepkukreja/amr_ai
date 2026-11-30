import pytest

from scripts.data.seal_indian_rider_training import yolo_labels


def test_seal_skips_partial_frame_instead_of_exporting_unknown_as_background():
    review = {"reviewed": True, "coverage": ["rider"], "boxes": []}
    assert yolo_labels(review) is None


def test_explicit_full_coverage_allows_empty_negatives_and_individual_vehicle_boxes():
    review = {"reviewed": True, "coverage": ["motorcycle", "bicycle", "rider", "pedestrian"],
              "boxes": []}
    assert yolo_labels(review) == ""
    review["boxes"] = [{"label": "rider", "box": [.25, .25, .75, .75]},
                       {"label": "motorcycle", "box": [0, .5, .5, 1]}]
    assert [line.split() for line in yolo_labels(review).splitlines()] == [
        ["1", "0.500000000", "0.500000000", "0.500000000", "0.500000000"],
        ["3", "0.250000000", "0.750000000", "0.500000000", "0.500000000"],
    ]


def test_invalid_geometry_in_checked_frame_is_rejected():
    review = {"reviewed": True, "coverage": ["motorcycle", "bicycle", "rider", "pedestrian"],
              "boxes": [{"label": "rider", "box": [.5, .5, .5, .8]}]}
    with pytest.raises(ValueError):
        yolo_labels(review)
