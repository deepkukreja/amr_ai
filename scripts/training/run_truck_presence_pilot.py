"""Train a truck-presence veto guard and replay the frozen road regression."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path

from scripts.evaluation.evaluate_road_vehicle_frames import read_review
from scripts.evaluation.evaluate_truck_gate import compare_strata
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import (
    CROP_CLASSES, DETECT_SETTINGS, EMBED_SETTINGS, embed_crops, load_crops,
)


PRESENCE_CUTOFFS = (.10, .20, .30, .40, .50)
FIT = {"seed": 20261204, "steps": 250, "lr": .03, "weight_decay": .001}


def select_presence_cutoff(tuning):
    selected, best_count = None, 0
    for cutoff in PRESENCE_CUTOFFS:
        vetoes = [present for present, original_veto, presence in tuning
                  if original_veto and presence <= cutoff]
        if not any(vetoes) and len(vetoes) > best_count:
            selected, best_count = cutoff, len(vetoes)
    return selected


def fit_presence(features, labels):
    import torch

    torch.manual_seed(FIT["seed"])
    target = torch.tensor([label == "truck" for label in labels], dtype=torch.float32)
    weight = (1 - target).sum() / target.sum()
    loss_function = torch.nn.BCEWithLogitsLoss(pos_weight=weight)
    head = torch.nn.Linear(features.shape[1], 1)
    optimizer = torch.optim.AdamW(head.parameters(), lr=FIT["lr"], weight_decay=FIT["weight_decay"])
    for _ in range(FIT["steps"]):
        optimizer.zero_grad()
        loss = loss_function(head(features).squeeze(1), target)
        loss.backward()
        optimizer.step()
    return head.eval()


def probabilities(features, original, presence, original_cutoff):
    import torch

    with torch.no_grad():
        confidence, top = original(features).softmax(dim=1).max(dim=1)
        old_veto = (top != CROP_CLASSES.index("truck")) & (confidence >= original_cutoff)
        scores = presence(features).squeeze(1).sigmoid()
    return list(zip(old_veto.tolist(), scores.tolist(), strict=True))


def crop_scores(rows, decisions, cutoff):
    report = {}
    for label, key in ((True, "truck_present"), (False, "truck_absent")):
        calls = [decision for row, decision in zip(rows, decisions, strict=True)
                 if (row["label"] == "truck") == label]
        report[key] = {"crops": len(calls), "original_vetoes": sum(old for old, _ in calls),
                       "guarded_vetoes": sum(old and cutoff is not None and score <= cutoff
                                             for old, score in calls)}
    return report


def replay(directory, frames, baseline, model, original, presence, original_cutoff, cutoff, device):
    positions, crops = [], []
    for row in frames:
        key = row["image_sha256"]
        for index, detection in enumerate(baseline[key]):
            if detection["label"] == "truck":
                crops.append((directory / row["image"], detection["box"]))
                positions.append((key, index))
    original_rejections, guarded_rejections = set(), set()
    if crops:
        features = embed_crops(model, crops, device)
        decisions = probabilities(features, original, presence, original_cutoff)
        for position, (old_veto, score) in zip(positions, decisions, strict=True):
            if old_veto:
                original_rejections.add(position)
                if cutoff is not None and score <= cutoff:
                    guarded_rejections.add(position)

    def remaining(rejections):
        return {key: [box for i, box in enumerate(boxes) if (key, i) not in rejections]
                for key, boxes in baseline.items()}

    return remaining(original_rejections), remaining(guarded_rejections)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("clean-crops", "overlap-crops", "pilot", "dataset", "baseline", "prior-holdout", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)

    directory = args.dataset.resolve()
    manifest, reviews, review_hashes = read_review(directory)
    seen_clips = {row["clip_id"] for row in manifest["frames"]}
    seen_hashes = set(reviews)
    clean, clean_hashes = load_crops(args.clean_crops.resolve(), seen_clips, seen_hashes)
    overlap, overlap_hashes = load_crops(args.overlap_crops.resolve(), seen_clips, seen_hashes)
    train = [row for row in clean + overlap if row["role"] == "train"]
    tune = [row for row in clean + overlap if row["role"] == "tuning"]
    test = [row for row in overlap if row["role"] == "test"]
    if any({row["label"] == "truck" for row in subset} != {True, False} for subset in (train, tune, test)):
        raise ValueError("Training, tuning and overlap test each need a truck and a look-alike")

    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    pilot = json.loads((args.pilot / "summary.json").read_text())
    if (pilot["checkpoint_sha256"] != profile.fingerprint
            or pilot["inputs_sha256"]["crop_review"] != clean_hashes or pilot["fit"]["embedding"] != EMBED_SETTINGS):
        raise ValueError("Clean crops or frozen original head configuration differ from the pilot")
    baseline_summary = json.loads((args.baseline / "summary.json").read_text())
    old_holdout = json.loads((args.prior_holdout / "summary.json").read_text())
    baseline_bytes = (args.baseline / "predictions.json").read_bytes()
    head_path = args.pilot / "head.pt"
    head_hash = hashlib.sha256(head_path.read_bytes()).hexdigest()
    if (baseline_summary["inputs_sha256"] != review_hashes or baseline_summary["settings"] != DETECT_SETTINGS
            or baseline_summary["checkpoint_sha256"] != profile.fingerprint
            or head_hash != old_holdout["inputs_sha256"]["pilot_head"]
            or pilot["veto_cutoff"] != old_holdout["veto_cutoff"]):
        raise ValueError("Baseline or frozen filter differs from the prior holdout")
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
    original.load_state_dict(torch.load(head_path, map_location="cpu", weights_only=True))
    original.eval()

    def embeddings(rows):
        return embed_crops(model, [(row["path"], row["box"]) for row in rows], args.device)

    labels = [row["label"] for row in train]
    presence = fit_presence(embeddings(train), labels)
    tune_decisions = probabilities(embeddings(tune), original, presence, pilot["veto_cutoff"])
    test_decisions = probabilities(embeddings(test), original, presence, pilot["veto_cutoff"])
    tuning = [(row["label"] == "truck", old, score)
              for row, (old, score) in zip(tune, tune_decisions, strict=True)]
    cutoff = select_presence_cutoff(tuning)
    old_predictions, predictions = replay(directory, manifest["frames"], baseline, model, original, presence,
                                          pilot["veto_cutoff"], cutoff, args.device)
    expected = json.loads((args.prior_holdout / "predictions.json").read_text())
    if old_predictions != expected:
        raise ValueError("Original gate decisions did not reproduce the frozen benchmark")
    original_scores = compare_strata(manifest, reviews, baseline, old_predictions)
    if original_scores != old_holdout["strata"]:
        raise ValueError("Original gate scores differ from the frozen benchmark")
    guarded_scores = compare_strata(manifest, reviews, baseline, predictions)
    report = {
        "scope": "Offline original-gate veto with a separately trained truck-presence guard",
        "original_head_sha256": head_hash, "checkpoint_sha256": profile.fingerprint,
        "input_sha256": {"clean": clean_hashes, "overlap": overlap_hashes, "road_regression": review_hashes,
                         "road_predictions": hashlib.sha256(baseline_bytes).hexdigest()},
        "fit": {**FIT, "labels": dict(Counter(labels)), "features": EMBED_SETTINGS},
        "original_cutoff": pilot["veto_cutoff"], "presence_cutoffs": PRESENCE_CUTOFFS,
        "presence_cutoff": cutoff, "tuning_crops": crop_scores(tune, tune_decisions, cutoff),
        "held_out_overlap_crops": crop_scores(test, test_decisions, cutoff),
        "road_regression": {key: {"baseline": scores["baseline"], "original_gate": scores["candidate"],
                                  "guarded_gate": guarded_scores[key]["candidate"]}
                            for key, scores in original_scores.items()},
    }
    args.output.mkdir(parents=True)
    torch.save(presence.state_dict(), args.output / "presence.pt")
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
