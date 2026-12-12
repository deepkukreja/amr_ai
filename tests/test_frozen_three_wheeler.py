from copy import deepcopy

import pytest

from scripts.evaluation.evaluate_frozen_three_wheeler import verify_pins
from scripts.evaluation.evaluate_three_wheeler_promotion import MIN_HEIGHT, SOURCE_REVISION
from scripts.training.run_truck_confusion_pilot import EMBED_SETTINGS


def test_pinned_comparison_rejects_head_reserve_and_protocol_changes():
    detector = {"imgsz": 960}
    previous_files = {"fit.json": "original-fit"}
    reserve_files = {"manifest.json": "frozen-frames"}
    model_hashes = {"coco_yolo26s": "base", "research_crop_head": "tuned"}
    previous = {
        "source_revision": SOURCE_REVISION, "inputs_sha256": previous_files,
        "model_sha256": model_hashes,
        "settings": {"detector": detector, "embed": EMBED_SETTINGS, "threshold": .60,
                     "minimum_height": MIN_HEIGHT},
    }
    reserve = {"source_revision": SOURCE_REVISION, "freeze_sha256": "freeze", "bound_inputs": reserve_files}
    assert verify_pins(previous, previous_files, reserve, "freeze", reserve_files, model_hashes, detector) == .60
    with pytest.raises(ValueError, match="checkpoint"):
        verify_pins(previous, previous_files, reserve, "freeze", reserve_files, {}, detector)
    with pytest.raises(ValueError, match="reserve"):
        verify_pins(previous, previous_files, reserve, "other", reserve_files, model_hashes, detector)
    with pytest.raises(ValueError, match="protocol"):
        verify_pins(previous, previous_files, reserve, "freeze", reserve_files, model_hashes, {})
    changed = deepcopy(previous)
    changed["inputs_sha256"]["fit.json"] = "different-fit"
    with pytest.raises(ValueError, match="candidate inputs"):
        verify_pins(changed, previous_files, reserve, "freeze", reserve_files, model_hashes, detector)
