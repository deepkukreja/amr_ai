import pytest

from scripts.data.build_vehicle_detector_pilot import clean_view, project_yolo


def test_complete_frame_stays_whole():
    assert clean_view([("truck", (.1, .2, .5, .7))], []) == (0, 0, 1, 1)


def test_crops_out_uncertainty_without_cutting_a_reviewed_vehicle():
    boxes = [("truck", (.58, .33, .94, .82))]
    assert clean_view(boxes, [(0, .3, .4, .8)]) == (.4, 0, 1, 1)
    line = project_yolo(boxes, (.4, 0, 1, 1)).split()
    assert line[0] == "1"
    assert list(map(float, line[1:])) == pytest.approx([.6, .575, .6, .49])


def test_skips_a_frame_when_only_narrow_slivers_can_be_recovered():
    assert clean_view([("truck", (.1, .1, .9, .9))], [(.33, 0, .67, 1)]) is None

def test_recovers_verified_vehicle_truncated_by_a_safe_crop():
    boxes = [("truck", (.10, .20, .75, .90))]
    view = clean_view(boxes, [(0, 0, .32, 1)])
    assert view == (.32, 0, 1, 1)
    assert len(project_yolo(boxes, view).splitlines()) == 1


@pytest.mark.parametrize("clip,digest", [("fit-clip", "different"), ("different", "fit-source")])
def test_prior_fit_overlap_uses_clip_and_original_source_hash(clip, digest):
    from scripts.evaluation.evaluate_indian_vehicle_detector_pilot import validate_fit_separation

    fit = {"frames": [{"clip_id": "fit-clip", "source_sha256": "fit-source",
                       "image_sha256": "crop-with-different-bytes"}]}
    holdout = {"frames": [{"clip_id": clip, "image_sha256": digest}]}
    with pytest.raises(ValueError, match="overlap"):
        validate_fit_separation(holdout, fit)
