from copy import deepcopy

import pytest

from scripts.evaluation.evaluate_three_wheeler_advisories import collect_advisories


def test_advisory_deduplication_retains_source_labels_and_proposal_indices():
    primary = [
        {"label": "car", "box": [.05, .1, .35, .6], "detector_score": .81},
        {"label": "truck", "box": [.05, .1, .34, .6], "detector_score": .61},
        {"label": "car", "box": [.38, .1, .61, .6], "detector_score": .7},
        {"label": "bus", "box": [.62, .1, .9, .6], "detector_score": .92},
    ]
    updated = deepcopy(primary)
    for i, score in enumerate((.77, .85, .72)):
        updated[i].update(source_label=primary[i]["label"], label="three_wheeler", classifier_score=score)
    before = deepcopy(primary)

    raw, selected = collect_advisories(primary, updated)
    assert [item["proposal_index"] for item in raw] == [0, 1, 2]
    assert [item["proposal_index"] for item in selected] == [1, 2]
    assert selected[0]["source_label"] == "truck"
    assert selected[0]["box"] == primary[1]["box"]
    assert primary == before

    updated[0]["box"][0] += .01
    with pytest.raises(ValueError, match="proposal geometry"):
        collect_advisories(primary, updated)


def test_legacy_duplicate_and_route_checks():
    from scripts.evaluation.audit_advisory_fit import conflicts

    def trace(lat, start):
        return [{"lat": lat, "lon": 77, "ts": start + i * 1000} for i in range(5)]

    gps = {"a": trace(28, 0), "b": trace(29, 200000)}
    row = {"clip_id": "a", "image_sha256": "original"}
    other = {"clip_id": "b", "image_sha256": "crop"}
    assert conflicts(row, [other], gps) == set()
    assert conflicts(row, [dict(other, source_sha256="original")], gps) == {"content"}
    assert conflicts(row, [row], gps) == {"clip", "content", "route", "sequence"}
    assert conflicts(row, [other], {}) == {"unverified"}
    gps["b"] = trace(28, 200000)
    assert conflicts(row, [other], gps) == {"route"}
    gps["b"] = trace(29, 100000)
    assert conflicts(row, [other], gps) == {"sequence"}


def test_partial_views_preserve_training_label_and_source():
    from scripts.evaluation.audit_advisory_fit import partial_views

    row = {"path": "example", "label": "car", "box": [0, 0, 1, 1]}
    crops, labels = partial_views([row])
    assert labels == ["car"] * 3
    assert crops == [("example", [0, 0, 1, 1]), ("example", [.2, 0, 1, 1]),
                     ("example", [0, 0, .8, 1])]


def test_target_turnover_detects_equal_count_regression():
    from scripts.evaluation.compare_advisory_targets import transition

    a, b = [{"label": "three_wheeler", "box": box}
            for box in ([0, 0, .3, .3], [.6, .6, 1, 1])]
    assert transition({"boxes": [a, b]}, [a], [b]) == {
        "kept": 0, "lost": 1, "gained": 1, "missed_by_both": 0}


def test_negative_receipt_uses_each_frozen_cutoff():
    from scripts.evaluation.natural_advisory_fit import negative_summary

    rows = [{"label": "car", "lighting": "night"}]
    scores = {name: [("autorickshaw", .7)] for name in ("previous", "current")}
    cutoffs = {"previous": .7, "current": .8}
    counts = negative_summary(rows, scores, cutoffs)
    assert counts["previous"]["night"] == {"crops": 1, "false_accepts": 1}
    assert counts["current"]["night"] == {"crops": 1, "false_accepts": 0}
    with pytest.raises(ValueError):
        negative_summary([], scores, cutoffs)
    with pytest.raises(ValueError):
        negative_summary([{"label": "autorickshaw"}], scores, cutoffs)


def test_recovery_requires_the_same_truth_index():
    from scripts.evaluation.compare_advisory_targets import transition

    a, b = [{"label": "three_wheeler", "box": box}
            for box in ([0, 0, .3, .3], [.6, .6, 1, 1])]
    review = {"boxes": [a, b]}
    assert transition(review, [], [b], [a])["recovered"] == 0
    assert transition(review, [], [a], [a])["recovered"] == 1
    assert transition(review, [a], [a], [a])["previously_lost"] == 0


def test_urban_extension_rejects_missing_routes_and_content_duplicates():
    from scripts.evaluation.urban_advisory_fit import check_new

    a = {"clip_id": "a", "image_sha256": "x"}
    b = {"clip_id": "b", "image_sha256": "x"}
    with pytest.raises(ValueError, match="unverified"):
        check_new(a, [b], {})
    with pytest.raises(ValueError, match="content"):
        check_new(a, [b], {"a": [{"lat": 28, "lon": 77, "ts": i} for i in range(5)],
                           "b": [{"lat": 29, "lon": 77, "ts": i + 150000} for i in range(5)]})


def test_calibration_requires_separation_on_all_three_tuning_classes():
    from scripts.evaluation.advisory_midpoint import midpoint

    labels = ["car", "truck", "autorickshaw", "autorickshaw"]
    assert midpoint(labels, [.1, .3, .9, .8])["cutoff"] == pytest.approx(.55)
    for scores in ([.1, .8, .9, .8], [.1, float("nan"), .9, .8], [.1]):
        with pytest.raises(ValueError):
            midpoint(labels, scores)
    with pytest.raises(ValueError):
        midpoint(["car", "autorickshaw"], [.2, .9])


def test_agreement_uses_proposal_identity_before_suppression():
    from scripts.evaluation.advisory_agreement import combine

    def run(indices):
        return {"primary": {"frame": []}, "raw_advisories": {"frame": [
            {"proposal_index": i, "box": [.2 * i, 0, .2 * i + .1, .1], "classifier_score": .9}
            for i in indices]}}

    result = combine(run([0, 1, 3]), run([1, 2, 3]), run([3]))
    assert [r["proposal_index"] for r in result["advisories"]["frame"]] == [1, 3]
    with pytest.raises(ValueError):
        combine(run([]), run([]), dict(run([]), primary={}))
