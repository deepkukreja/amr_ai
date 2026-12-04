"""Fit a regional truck-presence guard and replay the frozen overlap regression."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

from scripts.evaluation.compare_human_detection import score_boxes
from scripts.evaluation.evaluate_road_vehicle_frames import read_review
from scripts.evaluation.evaluate_truck_gate import compare_strata
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import (
    CROP_CLASSES, DETECT_SETTINGS, EMBED_SETTINGS, embed_crops, load_crops,
)
from scripts.training.run_truck_presence_pilot import FIT, crop_scores, fit_presence, probabilities


REGION_CUTOFFS = (.15, .25, .35, .45, .55, .65, .75)


def region_views(box):
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    return (tuple(box), (left, top, left + .6 * width, bottom), (right - .6 * width, top, right, bottom),
            (left, top, right, top + .6 * height), (left, bottom - .6 * height, right, bottom))


def select_region_cutoff(tuning):
    selected, best = None, 0
    for cutoff in REGION_CUTOFFS:
        vetoes = [truck for truck, original_veto, score in tuning if original_veto and score <= cutoff]
        if not any(vetoes) and len(vetoes) > best:
            selected, best = cutoff, len(vetoes)
    return selected


def project(box, region):
    l, t, r, b = box
    x1, y1, x2, y2 = region
    w, h = r - l, b - t
    return (l + w * x1, t + h * y1, l + w * x2, t + h * y2)


def load_regions(directory, checkpoint, clips, hashes):
    manifest_bytes = (directory / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    review_bytes = (directory / "reviews.json").read_bytes()
    reviews = json.loads(review_bytes)
    if manifest["checkpoint_sha256"] != checkpoint or manifest["settings"] != DETECT_SETTINGS:
        raise ValueError("Region proposal detector differs from the frozen baseline")
    if set(reviews) != {row["image_sha256"] for row in manifest["frames"]}:
        raise ValueError("Each region proposal needs one review")
    rows = []
    for row in manifest["frames"]:
        key, clip = row["image_sha256"], row["clip_id"]
        if key in hashes or clip in clips:
            raise ValueError("Region source overlaps another split or the road regression")
        hashes.add(key)
        clips.add(clip)
        path = (directory / row["image"]).resolve()
        if not path.is_relative_to(directory) or hashlib.sha256(path.read_bytes()).hexdigest() != key:
            raise ValueError("Region image bytes do not match the manifest")
        box = row["detector_box"]
        regions = reviews[key]
        if set(regions) != {"truck", "other"} or not any(regions.values()):
            raise ValueError("Mark visible truck or foreground regions")
        if row["role"] not in {"train", "tuning", "test"}:
            raise ValueError("Unknown region split")
        score_boxes([box, *regions["truck"], *regions["other"]], [])
        rows.append({**row, "path": path, "box": box, "regions": regions,
                     "label": "truck" if regions["truck"] else "other"})
    return rows, {"manifest": hashlib.sha256(manifest_bytes).hexdigest(),
                  "reviews": hashlib.sha256(review_bytes).hexdigest()}


def regional_decisions(model, items, original, head, original_cutoff, device):
    if not items:
        return []
    views = [(path, window) for path, box in items for window in region_views(box)]
    decisions = probabilities(embed_crops(model, views, device), original, head, original_cutoff)
    return [(decisions[i][0], max(score for _, score in decisions[i:i + 5]))
            for i in range(0, len(decisions), 5)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("clean-crops", "pilot", "dataset", "baseline", "prior-holdout", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--regions", type=Path, action="append", required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    directory = args.dataset.resolve()
    manifest, reviews, road_hashes = read_review(directory)
    clips = {frame["clip_id"] for frame in manifest["frames"]}
    hashes = set(reviews)
    clean, clean_hashes = load_crops(args.clean_crops.resolve(), clips, hashes)
    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    region_rows, region_hashes = [], {}
    for root in args.regions:
        rows, fingerprints = load_regions(root.resolve(), profile.fingerprint, clips, hashes)
        region_rows.extend(rows)
        region_hashes[root.name] = fingerprints

    pilot = json.loads((args.pilot / "summary.json").read_text())
    old = json.loads((args.prior_holdout / "summary.json").read_text())
    prior = json.loads((args.prior_holdout / "predictions.json").read_text())
    path = args.pilot / "head.pt"
    old_cutoff = pilot["veto_cutoff"]
    if (pilot["checkpoint_sha256"] != profile.fingerprint or pilot["fit"]["embedding"] != EMBED_SETTINGS
            or pilot["inputs_sha256"]["crop_review"] != clean_hashes
            or old["inputs_sha256"]["pilot_head"] != hashlib.sha256(path.read_bytes()).hexdigest()
            or old["veto_cutoff"] != old_cutoff
            or any(old["inputs_sha256"].get(k) != value for k, value in road_hashes.items())):
        raise ValueError("Original checkpoint, crop data or holdout differs")
    baseline_bytes = (args.baseline / "predictions.json").read_bytes()
    if hashlib.sha256(baseline_bytes).hexdigest() != old["inputs_sha256"]["baseline_predictions"]:
        raise ValueError("Baseline predictions differ from the frozen holdout")
    baseline = json.loads(baseline_bytes)

    os.environ.pop("ULTRALYTICS_API_KEY", None)
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", WANDB_MODE="disabled")
    import torch
    from ultralytics import YOLO
    from ultralytics.utils import SETTINGS

    dict.update(SETTINGS, {key: False for key in ("hub", "sync", "wandb", "mlflow", "comet", "clearml", "neptune")
                          if key in SETTINGS})
    dict.update(SETTINGS, {"api_key": ""})
    torch.set_num_threads(2)
    model = YOLO(str(profile.checkpoint))
    validate_model_names(profile, model.names)
    original = torch.nn.Linear(pilot["fit"]["feature_count"], len(CROP_CLASSES))
    original.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    original.eval()

    training = [(row["path"], row["box"], row["label"]) for row in clean if row["role"] == "train"]
    for row in region_rows:
        if row["role"] == "train":
            training.extend((row["path"], project(row["box"], region), label)
                            for label, regions in row["regions"].items() for region in regions)
    labels = [label for _, _, label in training]
    if {label == "truck" for label in labels} != {True, False}:
        raise ValueError("Training requires reviewed freight and background examples")
    vector = embed_crops(model, [(path, box) for path, box, _ in training], args.device)
    head = fit_presence(vector, labels)

    def scores(rows):
        return regional_decisions(model, [(row["path"], row["box"]) for row in rows],
                                  original, head, old_cutoff, args.device)

    tuning = [row for row in clean + region_rows if row["role"] == "tuning"]
    test = [row for row in region_rows if row["role"] == "test"]
    tune_scores = scores(tuning)
    test_scores = scores(test)
    cutoff = select_region_cutoff([(row["label"] == "truck", flag, score)
                                   for row, (flag, score) in zip(tuning, tune_scores, strict=True)])
    positions, candidate_items = [], []
    for row in manifest["frames"]:
        key = row["image_sha256"]
        for index, pred in enumerate(baseline[key]):
            if pred["label"] == "truck" and pred not in prior[key]:
                positions.append((key, index))
                candidate_items.append((directory / row["image"], pred["box"]))
    decisions = regional_decisions(model, candidate_items, original, head, old_cutoff, args.device)
    if not all(flag for flag, _ in decisions):
        raise ValueError("Frozen original veto did not reproduce")
    removed = {key for key, (_, score) in zip(positions, decisions, strict=True)
               if cutoff is not None and score <= cutoff}
    filtered = {key: [pred for i, pred in enumerate(items) if (key, i) not in removed]
                for key, items in baseline.items()}
    original_scores = compare_strata(manifest, reviews, baseline, prior)
    if original_scores != old["strata"]:
        raise ValueError("Frozen holdout scores changed")
    new_scores = compare_strata(manifest, reviews, baseline, filtered)
    report = {
        "scope": "Offline visible-region truck-presence pilot on previously frozen road clips",
        "checkpoint_sha256": profile.fingerprint, "original_head_sha256": old["inputs_sha256"]["pilot_head"],
        "input_sha256": {"clean": clean_hashes, "regions": region_hashes, "frozen_holdout": old["inputs_sha256"]},
        "fit": {**FIT, "labels": dict(Counter(labels)), "embedding": EMBED_SETTINGS},
        "regional_cutoffs": REGION_CUTOFFS, "cutoff": cutoff, "view_fraction": .6,
        "tuning": crop_scores(tuning, tune_scores, cutoff), "held_out_detector_crops": crop_scores(test, test_scores, cutoff),
        "road_regression": {key: {"baseline": value["baseline"], "original": value["candidate"],
                                  "regional": new_scores[key]["candidate"]}
                            for key, value in original_scores.items()},
    }
    args.output.mkdir(parents=True)
    torch.save(head.state_dict(), args.output / "regional.pt")
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
