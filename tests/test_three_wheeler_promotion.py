from copy import deepcopy
from pathlib import Path

import pytest

from scripts.evaluation import evaluate_three_wheeler_promotion as promotion


def split_fixture():
    groups, gps = {}, {}
    for number, role in enumerate(("train", "tuning", "holdout")):
        clip = f"clip{number}"
        timestamp = 1_773_000_000_000 + number * 150_000
        groups[role] = [{
            "clip_id": clip, "image_sha256": f"sha{number}", "frame_time_ms": timestamp,
            "source_name": f"{clip}/0000.jpg",
        }]
        gps[clip] = [{"lat": 28 + number * .003, "lon": 77, "ts": timestamp + i * 1000}
                     for i in range(5)]
    return groups, gps


def test_split_checks_route_time_and_source_independently():
    groups, gps = split_fixture()
    report = promotion.audit_splits(groups, gps)
    assert report["train/tuning"]["min_time_gap_ms"] == 146_000

    collision = deepcopy(gps)
    for point in collision["clip1"]:
        point["lat"] = 28
    with pytest.raises(ValueError, match="route or sequence"):
        promotion.audit_splits(groups, collision)

    for point in collision["clip1"]:
        point["lat"] = 28.003
        point["ts"] -= 35_000
    overlapping = deepcopy(groups)
    overlapping["tuning"][0]["frame_time_ms"] -= 35_000
    with pytest.raises(ValueError, match="route or sequence"):
        promotion.audit_splits(overlapping, collision)

    groups["tuning"][0]["image_sha256"] = groups["train"][0]["image_sha256"]
    with pytest.raises(ValueError, match="image_sha256 overlap"):
        promotion.audit_splits(groups, gps)


def test_threshold_and_relabel_keep_baseline_geometry_and_bus(monkeypatch):
    rows = [{"label": "autorickshaw"}, {"label": "autorickshaw"}, {"label": "truck"}]
    assert promotion.choose_threshold(rows, [
        ("autorickshaw", .98), ("autorickshaw", .82), ("autorickshaw", .79),
    ]) == .80
    assert promotion.choose_threshold(rows, [("truck", .98)] * 3) is None

    sample = [{"image_sha256": "frame", "path": Path("frame.jpg")}]
    proposals = {"frame": [
        {"label": "car", "box": [.2, .3, .4, .6], "detector_score": .7},
        {"label": "bus", "box": [.4, .5, .6, .7], "detector_score": .8},
    ]}
    original = deepcopy(proposals)

    def classify(model, head, boxes, device):
        assert boxes == [(Path("frame.jpg"), proposals["frame"][0]["box"])]
        return [("autorickshaw", .87)]

    monkeypatch.setattr(promotion, "classify", classify)
    new = promotion.candidate(None, None, sample, proposals, .80, "cpu")
    assert proposals == original
    assert new["frame"][0] == {**original["frame"][0], "label": "three_wheeler",
                               "source_label": "car", "classifier_score": .87}
    assert new["frame"][1] == original["frame"][1]
