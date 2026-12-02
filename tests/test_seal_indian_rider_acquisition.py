import hashlib
import json

import pytest

from scripts.data import seal_indian_rider_training as sealing
from scripts.data.seal_indian_rider_training import CLASSES, acquisition_frames, yolo_labels


def manifests(tmp_path, image="images/fresh_0001.jpg", clip="fresh", image_hash="candidate"):
    acquisition = tmp_path / "intake/manifest.json"
    acquisition.parent.mkdir()
    reserve = tmp_path / "reserve.json"
    acquisition.write_text(json.dumps({
        "role": "training candidates pending visual review",
        "frames": [{"clip_id": clip, "image": image, "image_sha256": image_hash}],
    }))
    reserve.write_text(json.dumps({
        "scope": "evaluation reserve",
        "frames": [{"clip_id": "reserved", "image_sha256": "reserved-bytes"}],
    }))
    return acquisition, reserve


def test_fresh_frames_are_bound_to_the_exact_approved_image_and_clip(tmp_path):
    acquisition, reserve = manifests(tmp_path)
    approved = acquisition_frames(acquisition, reserve, {"old"})
    image = acquisition.parent / "images/fresh_0001.jpg"
    assert approved == {(image, "fresh"): "candidate"}
    assert approved.get((image.with_name("fresh_0002.jpg"), "fresh")) is None


@pytest.mark.parametrize(("clip", "image_hash"), [
    ("old", "candidate"),
    ("reserved", "candidate"),
    ("fresh", "reserved-bytes"),
])
def test_fresh_intake_rejects_used_clips_and_reserved_image_bytes(tmp_path, clip, image_hash):
    acquisition, reserve = manifests(tmp_path, f"images/{clip}_0001.jpg", clip, image_hash)
    with pytest.raises(ValueError, match="Protected training input"):
        acquisition_frames(acquisition, reserve, {"old"})


def test_fresh_intake_rejects_source_outside_acquisition_directory(tmp_path):
    acquisition, reserve = manifests(tmp_path, "../fresh_0001.jpg")
    with pytest.raises(ValueError, match="Invalid acquisition image"):
        acquisition_frames(acquisition, reserve, {"old"})

def test_masked_review_cannot_enter_training():
    review = {"reviewed": True, "coverage": list(CLASSES), "boxes": [],
              "ignore_regions": [{"labels": ["rider"], "box": [.1, .1, .3, .3]}]}
    assert yolo_labels(review) is None


def test_reserve_protection_applies_to_existing_training_images(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    data = root / "datasets"
    data.mkdir(parents=True)
    image = data / "reserved_0001.jpg"
    image.write_bytes(b"old image")
    image_hash = hashlib.sha256(image.read_bytes()).hexdigest()
    batch = data / "batch"
    reviews = batch / "reviews"
    reviews.mkdir(parents=True)
    (batch / "selection.json").write_text(json.dumps({"frames": [{
        "partition": "training_audit", "audit_id": "01",
        "image": str(image), "group": "reserved", "image_sha256": image_hash,
    }]}))
    (reviews / "01.json").write_text(json.dumps({
        "reviewed": True, "coverage": list(CLASSES), "boxes": [], "image_sha256": image_hash,
    }))
    acquisition, reserve = manifests(data)
    monkeypatch.setattr(sealing, "ROOT", root)
    monkeypatch.setattr(sealing, "training_groups", lambda: {"reserved"})
    with pytest.raises(ValueError, match="Invalid, excluded, or repeated training clip"):
        sealing.seal([batch], data / "output", acquisition=acquisition, reserve=reserve)
    assert not (data / "output").exists()

def test_related_site_clip_is_protected_even_with_distinct_bytes(tmp_path):
    acquisition, reserve = manifests(tmp_path)
    manifest = json.loads(reserve.read_text())
    manifest["related_training_clips"] = [{"clip_id": "fresh", "reserve_clip_id": "reserved"}]
    reserve.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Protected training input"):
        acquisition_frames(acquisition, reserve, set())


def test_site_exclusion_requires_a_real_reserve_clip(tmp_path):
    acquisition, reserve = manifests(tmp_path)
    manifest = json.loads(reserve.read_text())
    manifest["related_training_clips"] = [{"clip_id": "somewhere", "reserve_clip_id": "missing"}]
    reserve.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Unknown linked reserve clip"):
        acquisition_frames(acquisition, reserve, set())
