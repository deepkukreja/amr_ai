import pytest

from scripts.evaluation.evaluate_truck_gate import validate_holdout


def frame(clip, image_hash, stratum="blind"):
    return {"clip_id": clip, "image_sha256": image_hash, "stratum": stratum}


@pytest.mark.parametrize("candidate", [frame("used", "new"), frame("new", "old")])
def test_rejects_fit_overlap_by_clip_or_image(candidate):
    with pytest.raises(ValueError, match="overlap"):
        validate_holdout([candidate], [frame("used", "old")])


def test_requires_known_sampling_stratum():
    with pytest.raises(ValueError, match="stratum"):
        validate_holdout([frame("test", "new", "pooled")], [frame("fit", "old")])
    validate_holdout([frame("test", "new", "night_challenge")], [frame("fit", "old")])
