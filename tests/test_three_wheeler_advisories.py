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
