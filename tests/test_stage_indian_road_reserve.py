import hashlib
import io
import json
import tarfile

import pytest

from scripts.data.stage_indian_road_reserve import stage


USED = "00000000-0000-0000-0000-000000000001"
FRESH = "00000000-0000-0000-0000-000000000002"


def write_shard(path, names):
    with tarfile.open(path, "w") as archive:
        for name in names:
            payload = name.encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(payload)
            archive.addfile(entry, io.BytesIO(payload))


def test_reserve_skips_known_clips_and_picks_one_middle_frame(tmp_path):
    first = tmp_path / "21.tar"
    second = tmp_path / "22.tar"
    middle = FRESH + "_0002.jpg"
    write_shard(first, [USED + "_0000.jpg", FRESH + "_0007.jpg", FRESH + "_0000.jpg"])
    write_shard(second, [middle, FRESH + "_0002.json", "../" + FRESH + "_0001.jpg"])
    out = tmp_path / "reserve"

    manifest = stage([second, first], {USED}, {FRESH: {"timeofday": "night"}}, out)

    assert manifest["scope"] == "evaluation reserve"
    assert manifest["excluded_clips"] == 1
    assert manifest["frames"] == [{
        "clip_id": FRESH,
        "source_archive": second.name,
        "image": f"images/{middle}",
        "image_sha256": hashlib.sha256(middle.encode()).hexdigest(),
        "timeofday": "night",
        "scene": "unknown",
        "weather": "unknown",
    }]
    assert json.loads((out / "manifest.json").read_text()) == manifest
    assert sorted(item.name for item in (out / "images").iterdir()) == [middle]
    assert not (out / "labels").exists()


def test_reserve_leaves_no_output_if_no_new_clips(tmp_path):
    shard = tmp_path / "21.tar"
    write_shard(shard, [USED + "_0000.jpg"])
    out = tmp_path / "reserve"

    with pytest.raises(ValueError, match="No unseen clips"):
        stage([shard], {USED}, {}, out)

    assert not out.exists()
