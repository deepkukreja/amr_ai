import pytest

from scripts.evaluation.evaluate_road_reserve import fresh_reserve, score_predictions


def frame(key, clip):
    return {"image_sha256": key, "clip_id": clip, "timeofday": "daytime"}


def test_first_score_excludes_previously_scored_frames_and_rejects_renamed_pilot_clip():
    previous = {"scope": "evaluation reserve", "frames": [frame("old", "a")]}
    pool = {"scope": "evaluation reserve", "frames": [frame("old", "a"), frame("fresh", "b")]}
    assert fresh_reserve(pool, previous)["frames"] == [frame("fresh", "b")]
    pool["frames"][1] = frame("fresh", "a")
    with pytest.raises(ValueError):
        fresh_reserve(pool, previous)


def test_coco_person_localizes_both_human_labels_without_scoring_rider_identity():
    manifest = {"scope": "evaluation reserve", "frames": [frame("fresh", "a")]}
    person = [.1, .1, .3, .4]
    rider = [.6, .5, .8, .9]
    reviews = {"fresh": {"reviewed": True, "coverage": ["pedestrian", "rider"], "image_sha256": "fresh",
                         "boxes": [{"label": "pedestrian", "box": person}, {"label": "rider", "box": rider}],
                         "ignore_regions": [{"labels": ["rider"], "box": [.3, .1, .5, .4]}]}}
    predictions = {"fresh": [{"label": "human", "box": b} for b in (person, rider, [.3, .1, .5, .4])]}
    report = score_predictions(manifest, reviews, predictions, {"human"})
    assert report["human"]["classes"]["human"]["tp"] == 2
    assert report["human"]["classes"]["human"]["ignored"] == 1
    assert "strict" not in report


def test_specialist_misclassifying_rider_loses_identity_but_keeps_human_match():
    manifest = {"scope": "evaluation reserve", "frames": [frame("fresh", "a")]}
    rider = [.6, .5, .8, .9]
    reviews = {"fresh": {"reviewed": True, "coverage": ["pedestrian", "rider"], "image_sha256": "fresh",
                         "boxes": [{"label": "rider", "box": rider}], "ignore_regions": []}}
    predictions = {"fresh": [{"label": "pedestrian", "box": rider}]}
    report = score_predictions(manifest, reviews, predictions, {"pedestrian", "rider"})
    assert report["strict"]["classes"]["rider"]["fn"] == 1
    assert report["strict"]["classes"]["pedestrian"]["fp"] == 1
    assert report["human"]["classes"]["human"]["tp"] == 1
