"""Stage one unscored Indian-road evaluation image per previously unused clip."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import tarfile


IMAGE_MEMBER = re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})_([0-9]+)\.jpg")


def stage(archives, excluded, scenes, out):
    candidates = defaultdict(list)
    for path in sorted(archives):
        with tarfile.open(path, "r:") as archive:
            for entry in archive:
                match = IMAGE_MEMBER.fullmatch(entry.name)
                if entry.isfile() and match:
                    clip, number = match.groups()
                    candidates[clip].append((int(number), path, entry))
    fresh = sorted(candidates.keys() - excluded)
    if not fresh:
        raise ValueError("No unseen clips in the supplied archives")

    members = []
    frames = []
    for clip in fresh:
        ordered = sorted(candidates[clip], key=lambda item: (item[0], item[1].name, item[2].name))
        _, path, entry = ordered[len(ordered) // 2]
        with tarfile.open(path, "r:") as archive:
            with archive.extractfile(entry) as image:
                payload = image.read()
        members.append((entry.name, payload))
        metadata = scenes.get(clip, {})
        frames.append({
            "clip_id": clip,
            "source_archive": path.name,
            "image": f"images/{entry.name}",
            "image_sha256": hashlib.sha256(payload).hexdigest(),
            "timeofday": metadata.get("timeofday", "unknown"),
            "scene": metadata.get("scene", "unknown"),
            "weather": metadata.get("weather", "unknown"),
        })
    if len({frame["image_sha256"] for frame in frames}) != len(frames):
        raise ValueError("Reserve contains identical images across different clips")

    manifest = {
        "scope": "evaluation reserve",
        "label_status": "pending visual review",
        "source_archives": sorted(path.name for path in archives),
        "excluded_clips": len(candidates.keys() & excluded),
        "frames": frames,
    }
    out.mkdir(parents=True)
    images = out / "images"
    images.mkdir()
    for name, payload in members:
        (images / name).write_bytes(payload)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def prior_clips(manifests):
    excluded = set()
    for manifest in manifests:
        with manifest.open(encoding="utf-8-sig", newline="") as handle:
            rows = csv.DictReader(handle)
            if not rows.fieldnames or "clip_id" not in rows.fieldnames:
                raise ValueError(f"Missing clip_id column: {manifest}")
            excluded.update(row["clip_id"] for row in rows if row["clip_id"])
    if not excluded:
        raise ValueError("No prior clip IDs in the supplied manifests")
    return excluded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", nargs="+", type=Path, required=True)
    parser.add_argument("--scene-attributes", type=Path, required=True)
    parser.add_argument("--exclude-manifest", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    excluded = prior_clips(args.exclude_manifest)
    scenes = json.loads(args.scene_attributes.read_text())
    manifest = stage(args.archive, excluded, scenes, args.output)
    print(json.dumps({
        "frames": len(manifest["frames"]),
        "excluded_clips": manifest["excluded_clips"],
        "lighting": Counter(frame["timeofday"] for frame in manifest["frames"]),
    }, indent=2))


if __name__ == "__main__":
    main()
