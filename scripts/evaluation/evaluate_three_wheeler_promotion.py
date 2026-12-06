"""Evaluate one advisory three-wheeler classifier on a frozen road holdout."""

import argparse
from collections import Counter
from itertools import combinations, product
import hashlib
import json
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path
from statistics import median

from scripts.evaluation.compare_human_detection import score_boxes
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, decode_image, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import (
    DETECT_SETTINGS, EMBED_SETTINGS, FIT_SETTINGS, classify, embed_crops, fit_head,
)


SOURCE_REVISION = "f9e0a43dcb47c92afd1209de5a35cd5af19438f4"
COCO_IDS = {2: "car", 7: "truck", 5: "bus"}
TARGET = "three_wheeler"
CLASSES = (*COCO_IDS.values(), TARGET)
CUTOFFS = (.95, .90, .85, .80, .70, .60, .50)
MIN_HEIGHT = .06
MIN_TRUTH = 5
MIN_TARGET_CLIPS = 3
MIN_DISTANCE_M = 150
MIN_TIME_MS = 120_000


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def distance_m(a, b):
    lat1, lat2 = radians(a["lat"]), radians(b["lat"])
    dlat, dlon = lat2 - lat1, radians(b["lon"] - a["lon"])
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 12_742_000 * asin(min(1, sqrt(h)))


def sequence_gap_ms(a, b):
    return max(a[0]["ts"], b[0]["ts"]) - min(a[-1]["ts"], b[-1]["ts"])


def audit_splits(groups, tracks):
    if set(groups) != {"train", "tuning", "holdout"} or not all(groups.values()):
        raise ValueError("Expected nonempty train, tuning and holdout groups")
    for rows in groups.values():
        for row in rows:
            track = tracks.get(row["clip_id"], [])
            if (len(track) < 5 or any(not isfinite(p["lat"]) or abs(p["lat"]) > 90
                                      or not isfinite(p["lon"]) or abs(p["lon"]) > 180
                                      or not 1_700_000_000_000 <= p["ts"] <= 1_850_000_000_000
                                      for p in track)
                    or any(not 0 < b["ts"] - a["ts"] <= 5000 for a, b in zip(track, track[1:]))
                    or not track[0]["ts"] - 1000 <= row["frame_time_ms"] <= track[-1]["ts"] + 1000):
                raise ValueError("Missing or invalid route and frame timestamp evidence")

    audit = {}
    for first, second in combinations(groups, 2):
        left, right = groups[first], groups[second]
        for key in ("clip_id", "image_sha256", "source_name"):
            if {r[key] for r in left} & {r[key] for r in right}:
                raise ValueError(f"Cross-role {key} overlap")
        min_dist, min_gap, pairs = float("inf"), float("inf"), 0
        for a, b in product({r["clip_id"] for r in left}, {r["clip_id"] for r in right}):
            track_a, track_b = tracks[a], tracks[b]
            gap = sequence_gap_ms(track_a, track_b)
            distance = min(distance_m(p, q) for p, q in product(track_a, track_b))
            if gap < MIN_TIME_MS or distance < MIN_DISTANCE_M:
                raise ValueError(f"Cross-role route or sequence overlap for {first} and {second}")
            min_dist, min_gap, pairs = min(min_dist, distance), min(min_gap, gap), pairs + 1
        audit[f"{first}/{second}"] = {"clip_pairs_checked": pairs,
                                     "min_sampled_distance_m": round(min_dist, 1),
                                     "min_time_gap_ms": min_gap}
    return audit


def frozen_inputs(path):
    freeze = read(path)
    directory = path.parent
    fingerprints = freeze["sha256"]
    names = {"manifest.json", "reviews.json", "fit.json", "provenance.json"}
    if names != fingerprints.keys() or any(digest(directory / n) != fingerprints[n] for n in names):
        raise ValueError("Invalid freeze hashes")
    groups = read(directory / "fit.json")
    manifest = read(directory / "manifest.json")
    reviews = read(directory / "reviews.json")
    provenance = read(directory / "provenance.json")
    if "holdout" in groups or provenance["source_revision"] != SOURCE_REVISION:
        raise ValueError("Unexpected holdout or source revision")
    groups["holdout"] = manifest["frames"]
    split = audit_splits(groups, provenance["gps"])
    for rows in groups.values():
        for row in rows:
            row["path"] = (directory / row["image"]).resolve()
            if digest(row["path"]) != row["image_sha256"]:
                raise ValueError("Input image hash mismatch")
    # Exercise the review validator before the fit sees any pixels.
    empty = {r["image_sha256"]: [] for r in groups["holdout"]}
    score_reserve(manifest, reviews, empty, set(CLASSES), classes=CLASSES)
    return groups, manifest, reviews, fingerprints, split


def choose_threshold(rows, decisions):
    pairs = list(zip(rows, decisions, strict=True))
    eligible = []
    for cutoff in CUTOFFS:
        accepted = [r["label"] for r, (label, score) in pairs
                    if label == "autorickshaw" and score >= cutoff]
        if accepted and all(label == "autorickshaw" for label in accepted):
            eligible.append((len(accepted), cutoff))
    return max(eligible)[1] if eligible else None


def baseline(model, rows, device, profile):
    predictions, times = {}, []
    for row in rows:
        image = decode_image(row["path"].read_bytes())
        result = model.predict(image, device=device, verbose=False, quantize=None,
                               classes=list(profile.names), **DETECT_SETTINGS)[0]
        predictions[row["image_sha256"]] = [
            {"label": COCO_IDS[int(label)], "box": box, "detector_score": score}
            for label, box, score in zip(result.boxes.cls.tolist(), result.boxes.xyxyn.tolist(),
                                         result.boxes.conf.tolist(), strict=True)
            if int(label) in COCO_IDS
        ]
        times.append(result.speed["inference"])
    return predictions, median(times[1:] or times)


def candidate(model, head, rows, predictions, cutoff, device):
    outputs = {key: [dict(box) for box in boxes] for key, boxes in predictions.items()}
    if cutoff is None:
        return outputs
    items, slots = [], []
    for row in rows:
        for pred in outputs[row["image_sha256"]]:
            if pred["label"] in {"car", "truck"} and pred["box"][3] - pred["box"][1] >= MIN_HEIGHT:
                slots.append(pred)
                items.append((row["path"], pred["box"]))
    for pred, (label, probability) in zip(slots, classify(model, head, items, device), strict=True):
        if label == "autorickshaw" and probability >= cutoff:
            pred.update(source_label=pred["label"], label=TARGET, classifier_score=probability)
    return outputs


def geometry_reference(manifest, reviews, predictions):
    counts = Counter()
    for row in manifest["frames"]:
        key = row["image_sha256"]
        review = reviews[key]
        if TARGET in review["coverage"]:
            truth = [b["box"] for b in review["boxes"] if b["label"] == TARGET]
            counts[row["timeofday"]] += score_boxes(truth, [p["box"] for p in predictions[key]])["tp"]
    return dict(counts)


def decision(base, new, target_clips):
    reasons = []
    for cls in CLASSES:
        if new["classes"].get(cls, {}).get("truth", 0) < MIN_TRUTH:
            reasons.append(f"{cls} has fewer than {MIN_TRUTH} labeled instances")
    if target_clips < MIN_TARGET_CLIPS:
        reasons.append(f"fewer than {MIN_TARGET_CLIPS} target-positive clips")
    for light, scored in base["lighting"].items():
        for cls, old in scored.items():
            changed = new["lighting"][light][cls]
            if changed["tp"] < old["tp"] or changed["fp"] > old["fp"]:
                reasons.append(f"{light} {cls} coverage or false positives regressed")
    target = new["classes"].get(TARGET, {})
    if not target.get("tp") or target.get("fp"):
        reasons.append("target requires at least one match and zero counted false positives")
    return {"decision": "retain" if reasons else "eligible_for_export_validation", "reasons": reasons}


def parity(first, second):
    result = Counter(unmatched_cpu=0, unmatched_cuda=0, matched=0)
    confidence, coordinates = [], []
    for key in first:
        for cls in CLASSES:
            a = [p for p in first[key] if p["label"] == cls]
            b = [p for p in second[key] if p["label"] == cls]
            match = score_boxes([p["box"] for p in a], [p["box"] for p in b], .99)
            result.update(unmatched_cpu=match["fn"], unmatched_cuda=match["fp"], matched=match["tp"])
            for m in match["matches"]:
                left, right = a[m["truth_index"]], b[m["prediction_index"]]
                confidence.append(abs(left["detector_score"] - right["detector_score"]))
                coordinates.extend(abs(x - y) for x, y in zip(left["box"], right["box"], strict=True))
    return {**result, "match_iou": .99, "max_detector_score_delta": max(confidence, default=None),
            "max_normalized_coordinate_delta": max(coordinates, default=None)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freeze", type=Path)
    parser.add_argument("output", type=Path, help="New local run directory")
    args = parser.parse_args()
    groups, manifest, reviews, fingerprints, split = frozen_inputs(args.freeze.resolve())
    args.output.mkdir(parents=True)

    import torch
    import ultralytics
    from ultralytics import YOLO

    torch.set_num_threads(4)
    device = "0" if torch.cuda.is_available() else "cpu"
    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    model = YOLO(str(profile.checkpoint))
    validate_model_names(profile, model.names)
    training, tuning = groups["train"], groups["tuning"]
    for cohort in (training, tuning):
        if {r["label"] for r in cohort} != {"autorickshaw", "car", "truck"}:
            raise ValueError("Fit and tuning both need reviewed auto-rickshaw, car and truck crops")
    crop_items = lambda rows: [(r["path"], r["box"]) for r in rows]
    head = fit_head(embed_crops(model, crop_items(training), device), [r["label"] for r in training])
    head_path = args.output / "crop_head.pt"
    torch.save(head.state_dict(), head_path)
    choices = classify(model, head, crop_items(tuning), device)
    cutoff = choose_threshold(tuning, choices)
    accepted = Counter(r["label"] for r, (label, score) in zip(tuning, choices, strict=True)
                       if cutoff is not None and label == "autorickshaw" and score >= cutoff)
    rows = groups["holdout"]
    target_clips = sum(any(b["label"] == TARGET for b in r["boxes"]) for r in reviews.values())
    report = {
        "source_revision": SOURCE_REVISION, "inputs_sha256": fingerprints,
        "model_sha256": {"coco_yolo26s": digest(profile.checkpoint), "research_crop_head": digest(head_path)},
        "coco_ids": COCO_IDS, "target": TARGET, "target_positive_clips": target_clips,
        "settings": {"detector": {**DETECT_SETTINGS, "profile": profile.id,
                                  "selected_coco_ids": list(profile.names), "quantize": None},
                     "embed": EMBED_SETTINGS, "fit": FIT_SETTINGS,
                     "threshold_candidates": CUTOFFS, "threshold": cutoff,
                     "minimum_height": MIN_HEIGHT, "minimum_truth": MIN_TRUTH,
                     "minimum_target_clips": MIN_TARGET_CLIPS, "min_sampled_route_distance_m": MIN_DISTANCE_M,
                     "min_sequence_gap_ms": MIN_TIME_MS},
        "environment": {"torch": torch.__version__, "ultralytics": ultralytics.__version__,
                        "gpu": torch.cuda.get_device_name() if device == "0" else None},
        "split": {role: {"clips": len({r["clip_id"] for r in data}),
                         "frames": len(data),
                         "crop_labels": dict(Counter(r["label"] for r in data if "label" in r))}
                  for role, data in groups.items()},
        "split_pairs": split, "tuning_accepts": dict(accepted), "devices": {},
    }
    outputs = {}
    for runtime in ("cpu", "0") if device == "0" else ("cpu",):
        base, detector_ms = baseline(YOLO(str(profile.checkpoint)), rows, runtime, profile)
        changed = candidate(YOLO(str(profile.checkpoint)), head, rows, base, cutoff, runtime)
        if any([p["box"] for p in base[k]] != [p["box"] for p in changed[k]] for k in base):
            raise RuntimeError("Candidate changed detector geometry")
        control = score_reserve(manifest, reviews, base, set(COCO_IDS.values()), classes=CLASSES,
                                minimum_prediction_height=MIN_HEIGHT)
        proposed = score_reserve(manifest, reviews, changed, set(CLASSES), classes=CLASSES,
                                 minimum_prediction_height=MIN_HEIGHT)
        report["devices"][runtime] = {
            "coco": control, "candidate": proposed, "target_localized_by_coco": geometry_reference(manifest, reviews, base),
            "decision": decision(control, proposed, target_clips), "median_detector_inference_ms": detector_ms,
        }
        outputs[runtime] = {"coco": base, "candidate": changed}
    if "0" in outputs:
        report["cpu_cuda_parity"] = {
            name: parity(outputs["cpu"][name], outputs["0"][name]) for name in ("coco", "candidate")}
    for name, data in (("predictions.local.json", outputs), ("aggregate.json", report)):
        (args.output / name).write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
