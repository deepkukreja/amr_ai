from scripts.evaluation.diagnose_three_wheeler_errors import target_error_counts


def test_counts_duplicate_other_class_and_unmatched_boxes_without_counting_ignores():
    review = {
        "coverage": ["three_wheeler", "car"],
        "boxes": [
            {"label": "three_wheeler", "box": [.1, .1, .25, .3]},
            {"label": "car", "box": [.3, .1, .45, .3]},
        ],
        "ignore_regions": [{"labels": ["three_wheeler"], "box": [.6, .1, .8, .4]}],
    }
    boxes = [
        [.1, .1, .25, .3],
        [.1, .12, .25, .3],
        [.3, .1, .45, .3],
        [.45, .1, .55, .3],
        [.6, .12, .78, .36],
        [.8, .1, .9, .15],
    ]
    predictions = [{"label": "three_wheeler", "box": box} for box in boxes]
    assert target_error_counts(review, predictions) == {
        "duplicate_target": 1, "overlaps_other_reviewed_class": 1, "no_reviewed_match": 1,
    }
