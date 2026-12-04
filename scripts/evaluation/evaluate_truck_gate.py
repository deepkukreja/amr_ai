"""Compare the frozen truck gate on separate blind and truck-enriched road samples."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from scripts.evaluation.evaluate_road_vehicle_frames import CLASSES, MINIMUM_HEIGHT, read_review
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import (
    CROP_CLASSES, CUTOFFS, DETECT_SETTINGS, EMBED_SETTINGS, apply_gate,
)


STRATA = ("blind", "night_challenge")


def validate_holdout(frames, earlier_frames):
    earlier_clips = {row["clip_id"] for row in earlier_frames}
    earlier_hashes = {row["image_sha256"] for row in earlier_frames}
    for frame in frames:
        if frame["stratum"] not in STRATA:
            raise ValueError("Unknown holdout sampling stratum")
        if frame["clip_id"] in earlier_clips or frame["image_sha256"] in earlier_hashes:
            raise ValueError("Holdout clip or image overlaps the pilot manifest")


def compare_strata(manifest, reviews, baseline, candidate):
    groups = {}
    for stratum in STRATA:
        frames = [frame for frame in manifest["frames"] if frame["stratum"] == stratum]
        if not frames:
            continue
        keys = [frame["image_sha256"] for frame in frames]
        sample = {**manifest, "frames": frames}
        truth = {key: reviews[key] for key in keys}
        groups[stratum] = {}
        for name, predictions in (("baseline", baseline), ("candidate", candidate)):
            groups[stratum][name] = score_reserve(
                sample, truth, {key: predictions[key] for key in keys}, set(CLASSES),
                classes=CLASSES, minimum_prediction_height=MINIMUM_HEIGHT,
            )
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--pilot-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    directory = args.dataset.resolve()
    manifest, reviews, hashes = read_review(directory)
    if any(set(review["coverage"]) != set(CLASSES) for review in reviews.values()):
        raise ValueError("All holdout frames need full car and truck coverage")
    pilot_manifest = args.pilot_manifest.read_bytes()
    validate_holdout(manifest["frames"], json.loads(pilot_manifest)["frames"])
    pilot_bytes = (args.pilot / "summary.json").read_bytes()
    pilot = json.loads(pilot_bytes)
    if hashlib.sha256(pilot_manifest).hexdigest() != pilot["inputs_sha256"]["crop_review"]["manifest.json"]:
        raise ValueError("Pilot metadata and training manifest differ")
    cutoff = pilot["veto_cutoff"]
    if cutoff not in CUTOFFS or pilot["fit"]["embedding"] != EMBED_SETTINGS:
        raise ValueError("Expected the frozen pilot cutoff and embedding settings")

    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    baseline = json.loads((args.baseline / "summary.json").read_text())
    if (baseline["inputs_sha256"] != hashes or baseline["checkpoint_sha256"] != profile.fingerprint
            or pilot["checkpoint_sha256"] != profile.fingerprint or baseline["settings"] != DETECT_SETTINGS
            or baseline["minimum_unmatched_box_height_fraction"] != MINIMUM_HEIGHT):
        raise ValueError("Review, baseline or pilot settings differ")
    raw = (args.baseline / "predictions.json").read_bytes()
    predictions = json.loads(raw)
    reproduced = score_reserve(manifest, reviews, predictions, set(CLASSES), classes=CLASSES,
                               minimum_prediction_height=MINIMUM_HEIGHT)
    if reproduced["classes"] != baseline["classes"] or reproduced["lighting"] != baseline["lighting"]:
        raise ValueError("Cached predictions did not reproduce the baseline")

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
    head = torch.nn.Linear(pilot["fit"]["feature_count"], len(CROP_CLASSES))
    head_file = args.pilot / "head.pt"
    head.load_state_dict(torch.load(head_file, map_location="cpu", weights_only=True))
    candidate = apply_gate(model, head.eval(), directory, manifest["frames"], predictions, cutoff, args.device)
    report = {
        "scope": manifest["task"],
        "inputs_sha256": {**hashes, "baseline_predictions": hashlib.sha256(raw).hexdigest(),
                          "pilot_report": hashlib.sha256(pilot_bytes).hexdigest(),
                          "pilot_head": hashlib.sha256(head_file.read_bytes()).hexdigest()},
        "checkpoint_sha256": profile.fingerprint,
        "veto_cutoff": cutoff,
        "detection_settings": DETECT_SETTINGS,
        "minimum_unmatched_box_height_fraction": MINIMUM_HEIGHT,
        "strata": compare_strata(manifest, reviews, predictions, candidate),
    }
    args.output.mkdir(parents=True)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "predictions.json").write_text(json.dumps(candidate, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
