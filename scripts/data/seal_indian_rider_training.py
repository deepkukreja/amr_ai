"""Seal fully covered Indian-road training reviews as a local YOLO image/label set."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re

from scripts.data.indian_rider_label_audit import CLASSES, ROOT, digest, source_rows
from scripts.evaluation.compare_human_detection import _box


def yolo_labels(review):
    if (review["reviewed"] is not True or set(review["coverage"]) != set(CLASSES)
            or review.get("ignore_regions")):
        return None
    lines = []
    for item in review["boxes"]:
        label = CLASSES.index(item["label"])
        x1, y1, x2, y2 = _box(item["box"])
        box = ((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1)
        lines.append(f"{label} " + " ".join(f"{coord:.9f}" for coord in box) + "\n")
    return "".join(lines)


def training_groups():
    index = ROOT / "datasets/indian_road_manual280_clean_v1/dataset_manifest.csv"
    with index.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    allowed = {row["clip_id"] for row in rows if row["model_split"] == "train"}
    excluded = {row["clip_id"] for row in rows if row["model_split"] != "train"}
    excluded.update(row["clip_id"] for row in source_rows("label_bridge"))
    return allowed - excluded


def reserve_clips(holdout):
    reserved = {row["clip_id"] for row in holdout["frames"]}
    related = holdout.get("related_training_clips", [])
    if any(row["reserve_clip_id"] not in reserved for row in related):
        raise ValueError("Unknown linked reserve clip")
    return reserved | {row["clip_id"] for row in related}


def acquisition_frames(acquisition, reserve, previously_indexed):
    """Allow only named, local images from new source clips outside the evaluation reserve."""
    intake = json.loads(acquisition.read_bytes())
    holdout = json.loads(reserve.read_bytes())
    if intake["role"] != "training candidates pending visual review":
        raise ValueError("Expected a training acquisition manifest")
    if holdout["scope"] != "evaluation reserve" or not holdout["frames"]:
        raise ValueError("Expected a nonempty evaluation reserve manifest")
    protected_clips = previously_indexed | reserve_clips(holdout)
    protected_images = {row["image_sha256"] for row in holdout["frames"]}
    source = acquisition.parent.resolve()
    permitted = {}
    digests = set()
    for row in intake["frames"]:
        image = (source / row["image"]).resolve()
        clip = row["clip_id"]
        image_hash = row["image_sha256"]
        if clip in protected_clips or image_hash in protected_images:
            raise ValueError(f"Protected training input: {image.name}")
        if not image.is_relative_to(source) or not image.name.startswith(clip + "_"):
            raise ValueError(f"Invalid acquisition image: {image.name}")
        if (image, clip) in permitted or image_hash in digests:
            raise ValueError(f"Repeated acquisition image: {image.name}")
        permitted[image, clip] = image_hash
        digests.add(image_hash)
    return permitted


def seal(batches, out, *, acquisition=None, reserve=None):
    if (acquisition is None) != (reserve is None):
        raise ValueError("Supply both acquisition and reserve manifests")
    allowed = training_groups()
    fresh = {}
    provenance = {}
    reserve_hashes = set()
    if acquisition is not None:
        indexed = allowed.copy()
        for path in (ROOT / "datasets").glob("indian*/*manifest*.csv"):
            with path.open(encoding="utf-8-sig", newline="") as handle:
                indexed.update(row["clip_id"] for row in csv.DictReader(handle) if row.get("clip_id"))
        fresh = acquisition_frames(acquisition, reserve, indexed)
        holdout = json.loads(reserve.read_bytes())
        allowed.difference_update(reserve_clips(holdout))
        reserve_hashes = {row["image_sha256"] for row in holdout["frames"]}
        provenance = {"acquisition_sha256": digest(acquisition), "reserve_sha256": digest(reserve)}
    groups = set()
    images = set()
    exported = []
    counts = Counter()
    for batch in batches:
        selection = json.loads((batch / "selection.json").read_text())
        for row in selection["frames"]:
            if row["partition"] != "training_audit":
                continue
            audit_id = row["audit_id"]
            if not re.fullmatch(r"[0-9]{2,4}", audit_id):
                raise ValueError("Invalid audit frame ID")
            review_file = batch / "reviews" / (audit_id + ".json")
            review = json.loads(review_file.read_bytes())
            text = yolo_labels(review)
            if text is None:
                counts["incomplete_reviews"] += 1
                continue
            image = ROOT / row["image"]
            group = row.get("clip_id", row.get("group"))
            acquired_hash = fresh.get((image.resolve(), group))
            if ((group not in allowed and acquired_hash is None)
                    or group in groups or not image.name.startswith(group + "_")
                    or not image.resolve().is_relative_to(ROOT / "datasets")):
                raise ValueError(f"Invalid, excluded, or repeated training clip: {image.name}")
            image_hash = digest(image)
            if (image_hash in images or image_hash in reserve_hashes or image_hash != row["image_sha256"]
                    or image_hash != review["image_sha256"]
                    or (acquired_hash is not None and image_hash != acquired_hash)):
                raise ValueError(f"Invalid or repeated training image: {image.name}")
            groups.add(group)
            images.add(image_hash)
            exported.append((image, group, image_hash, digest(review_file), text))
            counts.update(item["label"] for item in review["boxes"])
            counts["verified_empty_frames"] += not text
    if not exported:
        raise ValueError("No complete four-class training reviews to seal")

    out.mkdir(parents=True)
    image_dir, label_dir = out / "images/train", out / "labels/train"
    image_dir.mkdir(parents=True)
    label_dir.mkdir(parents=True)
    frames = []
    for image, group, image_hash, review_hash, text in exported:
        target = image_dir / image.name
        target.symlink_to(image.resolve())
        label = label_dir / (image.stem + ".txt")
        label.write_text(text)
        frames.append({"image": target.relative_to(out).as_posix(), "group": group,
                       "sha256": image_hash, "review_sha256": review_hash,
                       "yolo_label_sha256": hashlib.sha256(text.encode()).hexdigest()})
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps({"scope": "training only", "names": CLASSES,
                                    "frames": frames, **provenance}, indent=2) + "\n")
    print(json.dumps({"images": len(frames), "counts": counts,
                      "manifest_sha256": digest(manifest)}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--acquisition", type=Path, help="Manifest of new training review candidates")
    parser.add_argument("--reserve", type=Path, help="Full evaluation reserve manifest")
    args = parser.parse_args()
    batches = [batch.resolve() for batch in args.batch]
    output = args.output.resolve()
    acquisition = args.acquisition.resolve() if args.acquisition else None
    reserve = args.reserve.resolve() if args.reserve else None
    paths = (*batches, output, acquisition, reserve)
    if any(path is not None and not path.is_relative_to(ROOT / "datasets") for path in paths):
        raise ValueError("Use local input and output directories under datasets")
    seal(batches, output, acquisition=acquisition, reserve=reserve)


if __name__ == "__main__":
    main()
