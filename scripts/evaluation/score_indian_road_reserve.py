"""Score fixed Indian-road predictions with class-specific ignore regions."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from scripts.data.indian_rider_label_audit import CLASSES
from scripts.evaluation.compare_human_detection import _box, score_boxes


MATCH_IOU = .5
IGNORE_OVERLAP = .5


def checked_labels(labels, field, classes=CLASSES):
    values = set(labels)
    if not values <= set(classes):
        raise ValueError(f"Unknown {field} class")
    return values


def by_class(entries, allowed):
    groups = defaultdict(list)
    for item in entries:
        label = item["label"]
        if label not in allowed:
            raise ValueError(f"Unsupported box class: {label}")
        groups[label].append(_box(item["box"]))
    return groups


def fraction_inside(box, region):
    width = max(0, min(box[2], region[2]) - max(box[0], region[0]))
    height = max(0, min(box[3], region[3]) - max(box[1], region[1]))
    return width * height / ((box[2] - box[0]) * (box[3] - box[1]))


def score_review(review, predictions, supported, *, classes=CLASSES, minimum_prediction_height=0):
    if review["reviewed"] is not True:
        raise ValueError("Unreviewed reserve frame")
    coverage = checked_labels(review["coverage"], "coverage", classes)
    supported = checked_labels(supported, "prediction", classes)
    truth = by_class(review["boxes"], classes)
    detected = by_class(predictions, supported)
    regions = defaultdict(list)
    for region in review["ignore_regions"]:
        labels = checked_labels(region["labels"], "ignore", classes)
        box = _box(region["box"])
        if not labels or box == (0, 0, 1, 1):
            raise ValueError("Use a local ignore region with named classes")
        for label in labels:
            regions[label].append(box)

    scores = {}
    for label in classes:
        if label not in coverage or label not in supported:
            continue
        score = score_boxes(truth[label], detected[label], MATCH_IOU)
        matched = {item["prediction_index"] for item in score["matches"]}
        unmatched = [box for index, box in enumerate(detected[label])
                     if index not in matched and box[3] - box[1] + 1e-9 >= minimum_prediction_height]
        ignored = sum(any(fraction_inside(box, region) >= IGNORE_OVERLAP for region in regions[label])
                      for box in unmatched)
        scores[label] = {"tp": score["tp"], "fp": len(unmatched) - ignored,
                         "fn": score["fn"], "ignored": ignored}
    return scores


def summary(groups):
    report = {}
    for label, counts in groups.items():
        truth = counts["tp"] + counts["fn"]
        detections = counts["tp"] + counts["fp"]
        report[label] = {
            **counts, "truth": truth,
            "precision": counts["tp"] / detections if detections else None,
            "recall": counts["tp"] / truth if truth else None,
            "unmatched_per_frame": counts["fp"] / counts["frames"],
        }
    return report


def score_reserve(manifest, reviews, predictions, supported, *, classes=CLASSES, minimum_prediction_height=0):
    if manifest["scope"] != "evaluation reserve":
        raise ValueError("Expected an evaluation reserve")
    frames = manifest["frames"]
    hashes = {row["image_sha256"] for row in frames}
    clips = {row["clip_id"] for row in frames}
    if not frames or len(frames) != len(hashes) or len(frames) != len(clips):
        raise ValueError("Expected unique images and source clips")
    if hashes != reviews.keys() or hashes != predictions.keys():
        raise ValueError("Reviews and predictions must cover exactly the reserve manifest")
    if not checked_labels(supported, "prediction", classes):
        raise ValueError("Declare at least one supported class")

    overall = defaultdict(Counter)
    lighting = defaultdict(lambda: defaultdict(Counter))
    scored_frames = 0
    for frame in frames:
        key = frame["image_sha256"]
        review = reviews[key]
        if review["image_sha256"] != key:
            raise ValueError("Review image hash differs from the manifest")
        scores = score_review(review, predictions[key], supported, classes=classes,
                              minimum_prediction_height=minimum_prediction_height)
        scored_frames += bool(scores)
        for label, score in scores.items():
            counts = {"frames": 1, **score}
            overall[label].update(counts)
            lighting[frame["timeofday"]][label].update(counts)
    if not scored_frames:
        raise ValueError("No reviewed frames have coverage for the supported classes")

    return {
        "reviewed_frames": len(frames), "scored_frames": scored_frames,
        "matching_iou": MATCH_IOU, "ignore_prediction_area": IGNORE_OVERLAP,
        "classes": summary(overall),
        "lighting": {key: summary(value) for key, value in lighting.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inputs = {
        "manifest": args.manifest.read_bytes(), "reviews": args.reviews.read_bytes(),
        "predictions": args.predictions.read_bytes(),
    }
    manifest = json.loads(inputs["manifest"])
    for frame in manifest["frames"]:
        image = args.manifest.parent / frame["image"]
        if hashlib.sha256(image.read_bytes()).hexdigest() != frame["image_sha256"]:
            raise ValueError(f"Reserve image changed: {image.name}")
    predictions = json.loads(inputs["predictions"])
    report = score_reserve(manifest, json.loads(inputs["reviews"]),
                           predictions["frames"], predictions["classes"])
    report["inputs_sha256"] = {key: hashlib.sha256(raw).hexdigest() for key, raw in inputs.items()}
    report["prediction_protocol"] = predictions["protocol"]
    with args.output.open("x") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
