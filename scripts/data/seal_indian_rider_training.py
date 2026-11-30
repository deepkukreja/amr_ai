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
    if review["reviewed"] is not True or set(review["coverage"]) != set(CLASSES):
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


def seal(batches, out):
    allowed = training_groups()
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
            if (group not in allowed or group in groups or not image.name.startswith(group + "_")
                    or not image.resolve().is_relative_to(ROOT / "datasets")):
                raise ValueError(f"Invalid, excluded, or repeated training clip: {image.name}")
            image_hash = digest(image)
            if image_hash in images or image_hash != row["image_sha256"] or image_hash != review["image_sha256"]:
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
                                    "frames": frames}, indent=2) + "\n")
    print(json.dumps({"images": len(frames), "counts": counts,
                      "manifest_sha256": digest(manifest)}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    batches = [batch.resolve() for batch in args.batch]
    output = args.output.resolve()
    if any(not path.is_relative_to(ROOT / "datasets") for path in (*batches, output)):
        raise ValueError("Use local input and output directories under datasets")
    seal(batches, output)


if __name__ == "__main__":
    main()
