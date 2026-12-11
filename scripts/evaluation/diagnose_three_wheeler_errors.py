"""Explain errors on a previously scored three-wheeler reserve without running inference."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.evaluation.compare_human_detection import score_boxes
from scripts.evaluation.evaluate_three_wheeler_promotion import (
    CLASSES, COCO_IDS, MIN_HEIGHT, TARGET, digest, frozen_inputs, read,
)
from scripts.evaluation.score_indian_road_reserve import IGNORE_OVERLAP, MATCH_IOU, fraction_inside, score_reserve


def target_error_counts(review, predictions):
    """Partition the scorer's counted target false positives by reviewed overlap."""
    counts = Counter()
    if TARGET not in review["coverage"]:
        return counts
    truth = [b for b in review["boxes"] if b["label"] in review["coverage"]]
    target_truth = [b["box"] for b in truth if b["label"] == TARGET]
    target_predictions = [p for p in predictions if p["label"] == TARGET]
    matched = score_boxes(target_truth, [p["box"] for p in target_predictions], MATCH_IOU)
    matched_ids = {m["prediction_index"] for m in matched["matches"]}
    ignores = [r["box"] for r in review["ignore_regions"] if TARGET in r["labels"]]

    for index, prediction in enumerate(target_predictions):
        box = prediction["box"]
        if (index in matched_ids or box[3] - box[1] + 1e-9 < MIN_HEIGHT
                or any(fraction_inside(box, region) >= IGNORE_OVERLAP for region in ignores)):
            continue
        overlaps = [b["label"] for b in truth if score_boxes([b["box"]], [box], MATCH_IOU)["tp"]]
        if TARGET in overlaps:
            reason = "duplicate_target"
        elif overlaps:
            reason = "overlaps_other_reviewed_class"
        else:
            reason = "no_reviewed_match"
        counts[reason] += 1
    return counts


def analyze(manifest, reviews, baseline, candidate):
    control = score_reserve(manifest, reviews, baseline, set(COCO_IDS.values()),
                            classes=CLASSES, minimum_prediction_height=MIN_HEIGHT)
    scored = score_reserve(manifest, reviews, candidate, set(CLASSES),
                           classes=CLASSES, minimum_prediction_height=MIN_HEIGHT)
    reasons = defaultdict(Counter)
    for frame in manifest["frames"]:
        key = frame["image_sha256"]
        reasons[frame["timeofday"]].update(target_error_counts(reviews[key], candidate[key]))

    report = {}
    for light, before in control["lighting"].items():
        after = scored["lighting"][light]
        target_fp = after.get(TARGET, {}).get("fp", 0)
        if sum(reasons[light].values()) != target_fp:
            raise ValueError("Error categories diverge from the reserve scorer")
        report[light] = {
            "target_false_positives": target_fp,
            "target_error_categories": dict(reasons[light]),
            "baseline_class_match_delta": {cls: after[cls]["tp"] - metrics["tp"] for cls, metrics in before.items()},
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freeze", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path, help="New aggregate JSON file")
    args = parser.parse_args()
    _, manifest, reviews, hashes, _ = frozen_inputs(args.freeze.resolve())
    saved = read(args.predictions)
    report = {
        "input_sha256": {**hashes, "predictions": digest(args.predictions)},
        "devices": {name: analyze(manifest, reviews, rows["coco"], rows["candidate"])
                    for name, rows in saved.items()},
    }
    with args.output.open("x") as output:
        output.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
