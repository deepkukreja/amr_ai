import pytest

from scripts.data.repair_perception_splits import select_unseen, project_crop_boxes, split_tuning_groups, repair_sew_session_yamls


def test_hash_and_group_overlap_are_excluded(tmp_path):
    images = {}
    for name, contents in (("train.jpg", b"seen"), ("renamed.jpg", b"seen"),
                           ("same_clip.jpg", b"other"), ("clear.jpg", b"new"),
                           ("repeat.jpg", b"new")):
        target = tmp_path / name
        target.write_bytes(contents)
        images[name] = target
    train = [(images["train.jpg"], "drive-one")]
    test = [(images["renamed.jpg"], "drive-two"), (images["same_clip.jpg"], "drive-one"),
            (images["clear.jpg"], "drive-three"), (images["repeat.jpg"], "drive-four")]
    kept, excluded = select_unseen(test, train)
    assert kept == [(images["clear.jpg"], "drive-three")]
    assert [reason for _, reason in excluded] == ["training_image", "training_group", "repeated_image"]


def test_boxes_are_recomputed_in_crop_coordinates():
    boxes = [(0, (15, 30, 70, 70)), (0, (0, 0, 16, 13))]
    assert project_crop_boxes(boxes, (30, 20, 80, 100)) == [(0, (.4, .375, .8, .5))]


def test_zero_area_crop_cannot_generate_a_label():
    with pytest.raises(ValueError, match="Invalid crop"):
        project_crop_boxes([], (30, 20, 30, 100))


def test_tuning_and_comparison_keep_complete_disjoint_groups(tmp_path):
    first = (tmp_path / "one.jpg", "clip-a")
    second = (tmp_path / "two.jpg", "clip-b")
    third = (tmp_path / "three.jpg", "clip-a")
    fourth = (tmp_path / "four.jpg", "clip-c")
    tuning, comparison = split_tuning_groups([first, second, third, fourth], minimum=2)
    assert tuning == [first, third]
    assert comparison == [second, fourth]


def test_legacy_sew_yaml_is_backed_up_and_eval_only(tmp_path):
    import yaml

    session = tmp_path / "sew" / "session"
    (session / "images").mkdir(parents=True)
    (session / "labels").mkdir()
    current = session / "data.yaml"
    original = "path: /tmp/sew_session_eval_v1/session\ntrain: images\nval: images\nnames: [person]\n"
    current.write_text(original)
    backup = tmp_path / "archive"

    assert repair_sew_session_yamls(session.parent, backup) == 1
    assert (backup / "session" / "data.yaml").read_text() == original
    assert yaml.safe_load(current.read_text()) == {"train": None, "val": "images", "names": ["person"]}

    current.write_text(original)
    assert repair_sew_session_yamls(session.parent, backup) == 1
    assert (backup / "session" / "data.yaml").read_text() == original
    assert repair_sew_session_yamls(session.parent, backup) == 0
