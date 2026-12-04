"""Evaluate a fitted three-class road detector on original held-out frames."""

import argparse
import json
import os
from pathlib import Path

from scripts.data.build_vehicle_detector_pilot import CLASSES, sha
from scripts.evaluation.evaluate_road_vehicle_frames import MINIMUM_HEIGHT
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import DETECT_SETTINGS


COMMON = ("car", "truck")


def load_holdout(root, fit_manifest):
    source = root / "intake.json"
    if not source.is_file():
        source = root / "manifest.json"
    raw, annotations = source.read_bytes(), (root / "reviews.json").read_bytes()
    if sha(raw) not in fit_manifest["excluded_manifest_sha256"]:
        raise ValueError("Evaluation source was not reserved when exporting the fit data")
    manifest = json.loads(raw)
    reviews = json.loads(annotations)
    fit_clips = {row["clip_id"] for row in fit_manifest["frames"]}
    fit_images = {row["source_sha256"] for row in fit_manifest["frames"]}
    frames = []
    for row in manifest["frames"]:
        key = row["image_sha256"]
        if row["clip_id"] in fit_clips or key in fit_images:
            raise ValueError("Fit and evaluation source overlap")
        image = (root / row["image"]).resolve()
        if not image.is_relative_to(root) or sha(image.read_bytes()) != key:
            raise ValueError("Holdout image does not match its manifest")
        frames.append({**row, "timeofday": row.get("timeofday", row.get("lighting"))})
    frozen = {**manifest, "scope": "evaluation reserve", "frames": frames}
    score_reserve(frozen, reviews, {key: [] for key in reviews}, set(CLASSES), classes=CLASSES)
    return frozen, reviews, {"manifest": sha(raw), "review": sha(annotations)}


def predict(model, cohort, root, device, names):
    ids = [key for key, label in model.names.items() if label in names]
    predictions = {}
    for row in cohort["frames"]:
        boxes = model.predict(str(root / row["image"]), classes=ids, device=device,
                              verbose=False, **DETECT_SETTINGS)[0].boxes.cpu()
        predictions[row["image_sha256"]] = [
            {"label": model.names[int(i)], "box": b, "confidence": conf}
            for i, b, conf in zip(boxes.cls.tolist(), boxes.xyxyn.tolist(), boxes.conf.tolist(), strict=True)
        ]
    return predictions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, action="append", required=True)
    parser.add_argument("--fit-data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    raw_fit = (args.fit_data / "manifest.json").read_bytes()
    fit = json.loads(raw_fit)
    provenance = json.loads((args.run / "pilot_provenance.json").read_text())
    weights = args.run / "weights" / "best.pt"
    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    if (provenance["source_checkpoint_sha256"] != profile.fingerprint
            or provenance["dataset_manifest_sha256"] != sha(raw_fit)
            or provenance["candidate_sha256"] != sha(weights.read_bytes())):
        raise ValueError("Candidate model and fit provenance disagree")
    cohorts = {root.resolve(): load_holdout(root.resolve(), fit) for root in args.dataset}

    os.environ.pop("ULTRALYTICS_API_KEY", None)
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", WANDB_MODE="disabled")
    import torch
    from ultralytics import YOLO
    from ultralytics.utils import SETTINGS

    dict.update(SETTINGS, {key: False for key in ("hub", "sync", "wandb", "mlflow", "comet", "clearml", "neptune")
                          if key in SETTINGS})
    dict.update(SETTINGS, {"api_key": ""})
    torch.set_num_threads(2)
    baseline = YOLO(str(profile.checkpoint))
    validate_model_names(profile, baseline.names)
    candidate = YOLO(str(weights))
    if candidate.names != dict(enumerate(CLASSES)):
        raise ValueError("Candidate class IDs differ from the verified data")
    report = {"fit_provenance": provenance, "detection_settings": DETECT_SETTINGS,
              "minimum_unmatched_box_height_fraction": MINIMUM_HEIGHT, "evaluation": {}}
    local = {}
    for root, (manifest, reviews, fingerprints) in cohorts.items():
        result = {"input_sha256": fingerprints}
        raw_predictions = {}
        for name, model, classes in (("baseline", baseline, COMMON), ("candidate", candidate, CLASSES)):
            predicted = predict(model, manifest, root, args.device, classes)
            raw_predictions[name] = predicted
            result[name] = score_reserve(manifest, reviews, predicted, set(classes),
                                         classes=CLASSES, minimum_prediction_height=MINIMUM_HEIGHT)
        report["evaluation"][root.name] = result
        local[root.name] = raw_predictions
    args.output.mkdir(parents=True)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "predictions.json").write_text(json.dumps(local, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
