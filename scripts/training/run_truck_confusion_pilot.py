"""Fit and evaluate an offline three-class gate for COCO truck detections."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

from scripts.evaluation.compare_human_detection import score_boxes
from scripts.evaluation.evaluate_road_vehicle_frames import CLASSES, MINIMUM_HEIGHT, read_review
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names


CROP_CLASSES = ("autorickshaw", "car", "truck")
CUTOFFS = (.95, .85, .75, .65)
DETECT_SETTINGS = {"imgsz": 960, "conf": .25, "iou": .7, "nms": True,
                   "max_det": 300, "augment": False, "batch": 1}
EMBED_SETTINGS = {"imgsz": 256, "embed": [9], "rect": False, "verbose": False}
FIT_SETTINGS = {"seed": 20261204, "steps": 250, "lr": .03, "weight_decay": .001}


def reject_truck(decision, cutoff):
    label, confidence = decision
    return cutoff is not None and label in {"car", "autorickshaw"} and confidence >= cutoff


def choose_rejection_threshold(labels, decisions):
    pairs = list(zip(labels, decisions, strict=True))
    selected, best = None, 0
    for cutoff in CUTOFFS:
        vetoes = [label for label, decision in pairs if reject_truck(decision, cutoff)]
        if "truck" not in vetoes and len(vetoes) > best:
            selected, best = cutoff, len(vetoes)
    return selected


def load_crops(directory, seen_clips, seen_hashes):
    files = {name: (directory / name).read_bytes() for name in ("manifest.json", "reviews.json")}
    manifest = json.loads(files["manifest.json"])
    reviews = json.loads(files["reviews.json"])
    frame_hashes = set()
    accepted = []
    for frame in manifest["frames"]:
        key = frame["image_sha256"]
        clip = frame["clip_id"]
        if clip in seen_clips or key in seen_hashes:
            raise ValueError(f"Clip or image overlaps a different input: {clip}")
        seen_clips.add(clip)
        seen_hashes.add(key)
        frame_hashes.add(key)
        if key not in reviews:
            continue
        annotation = reviews[key]
        path = (directory / frame["image"]).resolve()
        if not path.is_relative_to(directory) or hashlib.sha256(path.read_bytes()).hexdigest() != key:
            raise ValueError(f"Invalid crop source: {path.name}")
        if annotation["label"] not in CROP_CLASSES:
            raise ValueError("Unknown reviewed crop class")
        score_boxes([annotation["box"], *annotation.get("additional_truck_boxes", [])], [])
        accepted.append({**frame, **annotation, "path": path})
    if set(reviews) - frame_hashes:
        raise ValueError("Reviews include images missing from the crop manifest")
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    return accepted, hashes


def embed_crops(model, items, device):
    import cv2
    import torch

    crops = []
    for path, box in items:
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Unreadable crop source: {path.name}")
        height, width = image.shape[:2]
        left, top, right, bottom = (round(v * scale) for v, scale in zip(
            box, (width, height, width, height), strict=True))
        crop = image[top:bottom, left:right]
        if not crop.size:
            raise ValueError(f"Empty crop: {path.name}")
        crops.append(crop)
    features = []
    for start in range(0, len(crops), 16):
        features.extend(model.embed(crops[start:start + 16], device=device, **EMBED_SETTINGS))
    return torch.nn.functional.normalize(torch.stack(features).float().cpu())


def fit_head(features, labels):
    import torch

    torch.manual_seed(FIT_SETTINGS["seed"])
    head = torch.nn.Linear(features.shape[1], len(CROP_CLASSES))
    optimizer = torch.optim.AdamW(head.parameters(), lr=FIT_SETTINGS["lr"],
                                  weight_decay=FIT_SETTINGS["weight_decay"])
    targets = torch.tensor([CROP_CLASSES.index(label) for label in labels])
    for _ in range(FIT_SETTINGS["steps"]):
        optimizer.zero_grad()
        loss = torch.nn.functional.cross_entropy(head(features), targets)
        loss.backward()
        optimizer.step()
    return head.eval()


def classify(model, head, items, device):
    import torch

    if not items:
        return []
    features = embed_crops(model, items, device)
    with torch.no_grad():
        confidence, classes = head(features).softmax(dim=1).max(dim=1)
    return [(CROP_CLASSES[index], probability)
            for index, probability in zip(classes.tolist(), confidence.tolist(), strict=True)]


def crop_result(rows, decisions, cutoff):
    summary = {}
    for label in CROP_CLASSES:
        predictions = [decision for row, decision in zip(rows, decisions, strict=True)
                       if row["label"] == label]
        counts = Counter(predicted for predicted, _ in predictions)
        summary[label] = {
            "crops": len(predictions),
            "predicted_as": {name: counts[name] for name in CROP_CLASSES},
            "truck_box_vetoes": sum(reject_truck(item, cutoff) for item in predictions),
        }
    return summary


def apply_gate(model, head, directory, frames, predictions, cutoff, device):
    if cutoff is None:
        return predictions
    items, positions = [], []
    for frame in frames:
        key = frame["image_sha256"]
        for index, prediction in enumerate(predictions[key]):
            if prediction["label"] == "truck":
                items.append((directory / frame["image"], prediction["box"]))
                positions.append((key, index))
    decisions = classify(model, head, items, device)
    rejected = {position for position, decision in zip(positions, decisions, strict=True)
                if reject_truck(decision, cutoff)}
    return {key: [row for index, row in enumerate(rows) if (key, index) not in rejected]
            for key, rows in predictions.items()}


def detect_night(rows, model, device):
    predictions = {}
    for row in rows:
        result = model.predict(str(row["path"]), classes=[7], device=device, verbose=False,
                               **DETECT_SETTINGS)[0]
        predictions[row["image_sha256"]] = [
            {"label": "truck", "box": box} for box in result.boxes.xyxyn.tolist()
        ]
    return predictions


def night_scores(rows, before, after):
    scores = Counter(frames=len(rows), reviewed_trucks=0, before=0, after=0)
    for row in rows:
        key = row["image_sha256"]
        truth = [row["box"], *row.get("additional_truck_boxes", [])]
        scores["reviewed_trucks"] += len(truth)
        scores["before"] += score_boxes(truth, [item["box"] for item in before[key]])["tp"]
        scores["after"] += score_boxes(truth, [item["box"] for item in after[key]])["tp"]
    return dict(scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crops", type=Path, required=True)
    parser.add_argument("--night", type=Path)
    parser.add_argument("--vehicle-review", type=Path, required=True)
    parser.add_argument("--vehicle-baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    vehicle_directory = args.vehicle_review.resolve()
    manifest, reviews, vehicle_hashes = read_review(vehicle_directory)
    seen_clips = {frame["clip_id"] for frame in manifest["frames"]}
    seen_hashes = set(reviews)
    crops_directory = args.crops.resolve()
    rows, crop_hashes = load_crops(crops_directory, seen_clips, seen_hashes)
    cohorts = {role: [row for row in rows if row["role"] == role]
               for role in ("train", "tuning", "test")}
    for role, cohort in cohorts.items():
        if {row["label"] for row in cohort} != set(CROP_CLASSES):
            raise ValueError(f"Missing reviewed vehicle class in {role}")
    night = [row for row in cohorts["test"] if row["label"] == "truck" and row["lighting"] == "night"]
    night_hashes = None
    supplemental = []
    if args.night:
        supplemental, night_hashes = load_crops(args.night.resolve(), seen_clips, seen_hashes)
        if any(row["label"] != "truck" or row["lighting"] != "night" or row["role"] != "night_challenge"
               for row in supplemental):
            raise ValueError("Expected only confirmed night trucks in the supplemental review")
        night.extend(supplemental)

    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    baseline = json.loads((args.vehicle_baseline / "summary.json").read_text())
    prediction_bytes = (args.vehicle_baseline / "predictions.json").read_bytes()
    predictions = json.loads(prediction_bytes)
    if (baseline["inputs_sha256"] != vehicle_hashes or baseline["checkpoint_sha256"] != profile.fingerprint
            or baseline["settings"] != DETECT_SETTINGS
            or baseline["minimum_unmatched_box_height_fraction"] != MINIMUM_HEIGHT
            or predictions.keys() != reviews.keys()):
        raise ValueError("Vehicle baseline provenance does not match the review, checkpoint and settings")

    os.environ.pop("ULTRALYTICS_API_KEY", None)
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", WANDB_MODE="disabled")
    import torch
    import ultralytics
    from ultralytics import YOLO
    from ultralytics.utils import SETTINGS

    dict.update(SETTINGS, {key: False for key in ("hub", "sync", "wandb", "mlflow", "comet", "clearml", "neptune")
                          if key in SETTINGS})
    dict.update(SETTINGS, {"api_key": ""})
    torch.set_num_threads(2)
    model = YOLO(str(profile.checkpoint))
    validate_model_names(profile, model.names)
    # Keep embedding and detection predictors separate so their persistent settings cannot mix.
    detector = YOLO(str(profile.checkpoint))
    labels = [row["label"] for row in cohorts["train"]]
    features = embed_crops(model, [(row["path"], row["box"]) for row in cohorts["train"]], args.device)
    head = fit_head(features, labels)
    decisions = {role: classify(model, head, [(row["path"], row["box"]) for row in cohorts[role]], args.device)
                 for role in ("tuning", "test")}
    cutoff = choose_rejection_threshold([row["label"] for row in cohorts["tuning"]], decisions["tuning"])

    def vehicle_scores(items):
        return score_reserve(manifest, reviews, items, set(CLASSES), classes=CLASSES,
                             minimum_prediction_height=MINIMUM_HEIGHT)["classes"]

    before = vehicle_scores(predictions)
    if before != baseline["classes"]:
        raise ValueError("Cached vehicle predictions do not reproduce the baseline scores")
    after = vehicle_scores(apply_gate(model, head, vehicle_directory, manifest["frames"],
                                      predictions, cutoff, args.device))
    night_before = detect_night(night, detector, args.device)
    night_after = apply_gate(model, head, crops_directory,
                             [{**row, "image": row["path"]} for row in night],
                             night_before, cutoff, args.device)
    report = {
        "scope": "Offline vehicle-crop classifier and paired truck veto diagnostics",
        "checkpoint_sha256": profile.fingerprint,
        "inputs_sha256": {"crop_review": crop_hashes, "night_review": night_hashes,
                          "vehicle_review": vehicle_hashes,
                          "vehicle_predictions": hashlib.sha256(prediction_bytes).hexdigest()},
        "torch": str(torch.__version__), "ultralytics": ultralytics.__version__,
        "device": torch.cuda.get_device_name(0) if args.device == "0" else "CPU",
        "fit": {**FIT_SETTINGS, "crop_counts": dict(Counter(labels)), "embedding": EMBED_SETTINGS,
                "feature_count": features.shape[1]},
        "threshold_candidates": CUTOFFS, "veto_cutoff": cutoff,
        "tuning_crops": crop_result(cohorts["tuning"], decisions["tuning"], cutoff),
        "held_out_crops": crop_result(cohorts["test"], decisions["test"], cutoff),
        "road_development": {"frames": len(reviews), "before": before, "after": after},
        "night_positive_check": {
            "held_out_crop_clip": night_scores([row for row in night if row["role"] == "test"],
                                                night_before, night_after),
            "prior_positive_review": night_scores(supplemental, night_before, night_after),
        },
        "detection_settings": DETECT_SETTINGS,
    }
    args.output.mkdir(parents=True)
    torch.save(head.state_dict(), args.output / "head.pt")
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
