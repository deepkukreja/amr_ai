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


def validate_fit_separation(manifest, fit_manifest):
    fit_clips = {row["clip_id"] for row in fit_manifest["frames"]}
    fit_images = {row["source_sha256"] for row in fit_manifest["frames"]}
    if any(row["clip_id"] in fit_clips or row["image_sha256"] in fit_images for row in manifest["frames"]):
        raise ValueError("Fit and evaluation source overlap")


def verify_fit(fit_data, run, checkpoint):
    raw = (fit_data / "manifest.json").read_bytes()
    provenance = json.loads((run / "pilot_provenance.json").read_text())
    weights = run / "weights" / "best.pt"
    if (provenance["source_checkpoint_sha256"] != checkpoint
            or provenance["dataset_manifest_sha256"] != sha(raw)
            or provenance["candidate_sha256"] != sha(weights.read_bytes())):
        raise ValueError("Candidate model and fit provenance disagree")
    return json.loads(raw), provenance, weights


def load_holdout(root, fit_manifest):
    source = root / "intake.json"
    if not source.is_file():
        source = root / "manifest.json"
    raw, annotations = source.read_bytes(), (root / "reviews.json").read_bytes()
    if sha(raw) not in fit_manifest["excluded_manifest_sha256"]:
        raise ValueError("Evaluation source was not reserved when exporting the fit data")
    manifest = json.loads(raw)
    reviews = json.loads(annotations)
    validate_fit_separation(manifest, fit_manifest)
    frames = []
    for row in manifest["frames"]:
        key = row["image_sha256"]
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
    parser.add_argument("--prior-fit-data", type=Path, help="Sealed dataset for an older comparison model")
    parser.add_argument("--prior-run", type=Path, help="An older three-class detector to compare")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    if (args.prior_fit_data is None) != (args.prior_run is None):
        parser.error("--prior-fit-data and --prior-run must be supplied together")
    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    fit, provenance, weights = verify_fit(args.fit_data, args.run, profile.fingerprint)
    cohorts = {root.resolve(): load_holdout(root.resolve(), fit) for root in args.dataset}
    prior_provenance = None
    if args.prior_run is not None:
        prior_fit, prior_provenance, prior_weights = verify_fit(args.prior_fit_data, args.prior_run, profile.fingerprint)
        for manifest, _, _ in cohorts.values():
            validate_fit_separation(manifest, prior_fit)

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
    methods = [("baseline", baseline, COMMON)]
    fitted = [("candidate", weights)]
    if prior_provenance is not None:
        fitted.append(("prior", prior_weights))
    for name, checkpoint in fitted:
        model = YOLO(str(checkpoint))
        if model.names != dict(enumerate(CLASSES)):
            raise ValueError("Candidate class IDs differ from the verified data")
        methods.append((name, model, CLASSES))
    report = {"fit_provenance": provenance, "detection_settings": DETECT_SETTINGS,
              "minimum_unmatched_box_height_fraction": MINIMUM_HEIGHT, "evaluation": {}}
    if prior_provenance is not None:
        report["prior_fit_provenance"] = prior_provenance
    local = {}
    for root, (manifest, reviews, fingerprints) in cohorts.items():
        result = {"input_sha256": fingerprints}
        raw_predictions = {}
        for name, model, classes in methods:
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
