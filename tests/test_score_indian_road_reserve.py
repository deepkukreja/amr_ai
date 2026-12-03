import pytest

from scripts.evaluation.score_indian_road_reserve import score_review, score_reserve


def box(label, coordinates):
    return {"label": label, "box": coordinates}


def test_confirmed_matches_take_priority_over_ignore_regions():
    exact = [.05, .05, .15, .15]
    review = {
        "reviewed": True,
        "coverage": ["rider", "motorcycle"],
        "boxes": [box("rider", exact), box("rider", [.3, .3, .4, .4])],
        "ignore_regions": [{"labels": ["rider"], "box": [0, 0, .25, .25]}],
    }
    predictions = [
        box("rider", exact),
        box("rider", [.09, .16, .12, .2]),
        box("rider", [.7, .7, .8, .8]),
        box("motorcycle", exact),
        box("bicycle", exact),
    ]

    assert score_review(review, predictions, ("rider", "motorcycle", "bicycle")) == {
        "rider": {"tp": 1, "fp": 1, "fn": 1, "ignored": 1},
        "motorcycle": {"tp": 0, "fp": 1, "fn": 0, "ignored": 0},
    }


def test_crossing_ignore_area_counts_only_when_half_of_prediction_is_inside():
    review = {
        "reviewed": True, "coverage": ["rider"], "boxes": [],
        "ignore_regions": [{"labels": ["rider"], "box": [0, 0, .5, 1]}],
    }
    predictions = [box("rider", [.375, .25, .625, .75]), box("rider", [.4, .25, .9, .75])]
    assert score_review(review, predictions, ["rider"])["rider"] == {
        "tp": 0, "fp": 1, "fn": 0, "ignored": 1,
    }


def test_invalid_or_unreviewed_ignore_annotations_are_rejected():
    review = {"reviewed": False, "coverage": ["rider"], "boxes": [], "ignore_regions": []}
    with pytest.raises(ValueError, match="Unreviewed"):
        score_review(review, [], ["rider"])
    review["reviewed"] = True
    review["ignore_regions"] = [{"labels": ["scooter"], "box": [.1, .1, .2, .2]}]
    with pytest.raises(ValueError, match="Unknown ignore class"):
        score_review(review, [], ["rider"])


def test_report_requires_exact_frame_alignment_and_reports_class_support():
    manifest = {"scope": "evaluation reserve", "frames": [
        {"clip_id": "a", "timeofday": "night", "image_sha256": "a"},
        {"clip_id": "b", "timeofday": "daytime", "image_sha256": "b"},
    ]}
    empty = {"reviewed": True, "boxes": [], "ignore_regions": []}
    reviews = {
        "a": {**empty, "coverage": ["rider"], "image_sha256": "a"},
        "b": {**empty, "coverage": ["motorcycle"], "image_sha256": "b"},
    }
    with pytest.raises(ValueError, match="exactly the reserve"):
        score_reserve(manifest, reviews, {"a": []}, ["rider"])
    report = score_reserve(manifest, reviews, {"a": [], "b": []}, ["rider"])
    assert report["classes"]["rider"]["frames"] == 1
    assert report["classes"]["rider"]["truth"] == 0
    assert report["classes"]["rider"]["recall"] is None
    assert "motorcycle" not in report["classes"]
    assert list(report["lighting"]) == ["night"]


def test_vehicle_profile_scores_visible_boxes_and_local_ignores():
    from scripts.evaluation.score_indian_road_reserve import score_reserve

    manifest = {"scope": "evaluation reserve", "frames": [
        {"clip_id": "one", "image_sha256": "hash", "timeofday": "night"},
    ]}
    reviews = {"hash": {"reviewed": True, "image_sha256": "hash",
                        "coverage": ["car", "truck"],
                        "boxes": [{"label": "car", "box": [.1, .2, .3, .27]}],
                        "ignore_regions": [{"labels": ["truck"], "box": [.5, .4, .8, .65]}]}}
    predictions = {"hash": [
        {"label": "car", "box": [.1, .2, .3, .255]},
        {"label": "car", "box": [.1, .85, .2, .88]},
        {"label": "car", "box": [.1, .7, .3, .9]},
        {"label": "truck", "box": [.5, .4, .8, .65]},
        {"label": "truck", "box": [.6, .1, .8, .3]},
    ]}
    result = score_reserve(manifest, reviews, predictions, {"car", "truck"},
                           classes=("car", "truck"), minimum_prediction_height=.06)
    car, truck = result["classes"]["car"], result["classes"]["truck"]
    assert (car["tp"], car["fp"], car["fn"]) == (1, 1, 0)
    assert (truck["fp"], truck["ignored"], truck["truth"]) == (1, 1, 0)
