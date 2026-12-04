"""Export verified images or ambiguity-free views for the three-class road pilot."""

import argparse
from collections import Counter
import hashlib
from itertools import combinations, product
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from scripts.evaluation.compare_human_detection import _box


CLASSES = ("car", "truck", "three_wheeler")
FULL = (0, 0, 1, 1)


def area(box):
    l, t, r, b = box
    return (r - l) * (b - t)


def overlap(a, b):
    return (max(0, min(a[2], b[2]) - max(a[0], b[0]))
            * max(0, min(a[3], b[3]) - max(a[1], b[1])))


def intersection(a, b):
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def recoverable(box, view):
    clipped = intersection(box, view)
    return overlap(box, view) >= .45 * area(box) and clipped[3] - clipped[1] >= .06


def clean_view(boxes, ignored):
    """Keep verified labels and their context while removing unresolved regions."""
    if not ignored:
        return FULL
    xs = sorted({0, 1, *(x for l, _, r, _ in ignored for x in (l, r))})
    ys = sorted({0, 1, *(y for _, t, _, b in ignored for y in (t, b))})
    best, best_rank = None, (0, 0, 0)
    for (l, r), (t, b) in product(combinations(xs, 2), combinations(ys, 2)):
        view = (l, t, r, b)
        if r - l < .30 or b - t < .30 or any(overlap(view, mask) for mask in ignored):
            continue
        included = [box for _, box in boxes if overlap(box, view)]
        if (boxes and not included) or any(not recoverable(box, view) for box in included):
            continue
        rank = (len(included), sum(intersection(box, view) == box for box in included), area(view))
        if rank > best_rank:
            best, best_rank = view, rank
    return best


def project_yolo(boxes, view):
    l, t, r, b = view
    width, height = r - l, b - t
    lines = []
    for label, box in boxes:
        if overlap(box, view) == 0:
            continue
        x1, y1, x2, y2 = intersection(box, view)
        geometry = (((x1 + x2) / 2 - l) / width, ((y1 + y2) / 2 - t) / height,
                    (x2 - x1) / width, (y2 - y1) / height)
        lines.append(f"{CLASSES.index(label)} " + " ".join(f"{v:.9f}" for v in geometry) + "\n")
    return "".join(lines)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def export(intake, reviews_path, holdout_paths, output):
    from PIL import Image

    source = intake.parent.resolve()
    manifest_bytes, review_bytes = intake.read_bytes(), reviews_path.read_bytes()
    frames = json.loads(manifest_bytes)["frames"]
    reviews = json.loads(review_bytes)
    if not reviews.keys() <= {row["image_sha256"] for row in frames}:
        raise ValueError("Review contains an unknown image")
    blocked_clips, blocked_hashes = set(), set()
    holdout_fingerprints = []
    for holdout in holdout_paths:
        raw = holdout.read_bytes()
        holdout_fingerprints.append(sha(raw))
        for row in json.loads(raw)["frames"]:
            blocked_clips.add(row["clip_id"])
            blocked_hashes.add(row["image_sha256"])
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    saved, skipped = [], Counter()
    label_counts = {"train": Counter(), "val": Counter()}
    frame_counts = Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".vehicle-export-", dir=output.parent) as temp:
        staging = Path(temp) / "export"
        for split in label_counts:
            (staging / "images" / split).mkdir(parents=True)
            (staging / "labels" / split).mkdir(parents=True)
        for row in frames:
            key, clip = row["image_sha256"], row["clip_id"]
            if key not in reviews:
                continue
            if key in blocked_hashes or clip in blocked_clips:
                raise ValueError("Reviewed clip or image overlaps a holdout or an earlier row")
            blocked_hashes.add(key)
            blocked_clips.add(clip)
            review = reviews[key]
            if (review["reviewed"] is not True or set(review["coverage"]) != set(CLASSES)
                    or review["image_sha256"] != key):
                raise ValueError("Expected a full three-class review with matching provenance")
            if row["role"] not in {"train", "tuning"}:
                raise ValueError("Unexpected source role")
            split = "train" if row["role"] == "train" else "val"
            boxes = [(item["label"], _box(item["box"])) for item in review["boxes"]]
            if any(label not in CLASSES for label, _ in boxes):
                raise ValueError("Unexpected vehicle label")
            ignored = [_box(item["box"]) for item in review["ignore_regions"]]
            view = clean_view(boxes, ignored)
            if view is None:
                skipped["no_safe_view"] += 1
                continue

            path = (source / row["image"]).resolve()
            if not path.is_relative_to(source) or sha(path.read_bytes()) != key:
                raise ValueError("Source image hash differs from the verified intake")
            filename = f"{key[:24]}.jpg"
            image = staging / "images" / split / filename
            if view == FULL:
                shutil.copyfile(path, image)
            else:
                with Image.open(path) as frame:
                    l, t, r, b = view
                    w, h = frame.size
                    pixels = (math.ceil(l * w), math.ceil(t * h), math.floor(r * w), math.floor(b * h))
                    view = tuple(value / axis for value, axis in zip(pixels, (w, h, w, h), strict=True))
                    if any(overlap(box, view) and not recoverable(box, view) for _, box in boxes):
                        skipped["pixel_rounding_would_cut_target"] += 1
                        continue
                    frame.crop(pixels).convert("RGB").save(image, quality=95)
            text = project_yolo(boxes, view)
            (staging / "labels" / split / f"{Path(filename).stem}.txt").write_text(text)
            frame_counts[split] += 1
            label_counts[split].update(label for label, box in boxes if overlap(box, view))
            saved.append({"clip_id": clip, "source_sha256": key, "image": f"images/{split}/{filename}",
                          "image_sha256": sha(image.read_bytes()), "label_sha256": sha(text.encode()),
                          "split": split, "lighting": row["lighting"], "view": view})
        if any(set(labels) != set(CLASSES) for labels in label_counts.values()):
            raise ValueError("Train and tuning exports each need all three verified vehicle classes")
        config = {"path": output.as_posix(), "train": "images/train", "val": "images/val", "names": CLASSES}
        (staging / "data.yaml").write_text(json.dumps(config, indent=2) + "\n")
        report = {"scope": "Verified three-class road detector development data",
                  "source_manifest_sha256": sha(manifest_bytes), "reviews_sha256": sha(review_bytes),
                  "excluded_manifest_sha256": holdout_fingerprints, "frame_counts": dict(frame_counts),
                  "label_counts": label_counts, "skipped": dict(skipped), "frames": saved}
        (staging / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
        staging.rename(output)
    print(json.dumps({key: report[key] for key in ("frame_counts", "label_counts", "skipped")}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("intake", "reviews", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, required=True, action="append")
    args = parser.parse_args()
    export(args.intake, args.reviews, args.holdout, args.output)


if __name__ == "__main__":
    main()
