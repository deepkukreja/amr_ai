"""Compare a tuning-only midpoint cutoff to the pinned urban development run."""

import argparse
import json
from pathlib import Path

from scripts.evaluation.evaluate_three_wheeler_advisories import advisory_predictions, summarize
from scripts.evaluation.evaluate_three_wheeler_promotion import candidate, digest, frozen_inputs, read
from scripts.evaluation.urban_advisory_fit import FrozenEncoder, SNAPSHOT
from scripts.laptop_demo import ROOT
from scripts.training.run_truck_confusion_pilot import CROP_CLASSES, embed_crops


def midpoint(labels, probabilities):
    pairs = list(zip(labels, probabilities, strict=True))
    if set(labels) != set(CROP_CLASSES) or any(not 0 <= p <= 1 for _, p in pairs):
        raise ValueError("Require three-class tuning labels and probabilities")
    low = max(p for label, p in pairs if label != "autorickshaw")
    high = min(p for label, p in pairs if label == "autorickshaw")
    if low >= high:
        raise ValueError("Tuning classes overlap")
    return {"max_negative": low, "min_positive": high, "cutoff": (low + high) / 2}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rescore", action="store_true")
    args = parser.parse_args()
    base = ROOT / "results/local/advisory_urban_v3"
    output = ROOT / "results/local/advisory_midpoint_v3"
    receipt = read(base / "aggregate.json")
    if digest(base / "aggregate.json") != digest(ROOT / "results/research/20261214/advisory_urban_v3.json"):
        raise ValueError("Urban receipt changed")
    pins = receipt["input_sha256"]
    for name, expected in receipt["extension"]["urban"]["encoder_files"].items():
        if digest(SNAPSHOT / name) != expected:
            raise ValueError("Encoder changed")
    weights = base / "crop_head.pt"
    if digest(weights) != receipt["model_sha256"]["advisory_crop_head"]:
        raise ValueError("Head changed")
    sets = {}
    for name, folder, pin in (
        ("december_06", "indian_three_wheeler_promotion_v1", "historical"),
        ("december_11", "indian_three_wheeler_followup_freeze_v1", "expanded"),
    ):
        freeze = ROOT / "datasets" / folder / "freeze.json"
        if digest(freeze) != pins[pin + "_freeze"]:
            raise ValueError("Frozen review changed")
        groups, manifest, reviews, _, _ = frozen_inputs(freeze)
        source = "three_wheeler_promotion_v1_reference" if pin == "historical" else "three_wheeler_fixed_reserve_20261212"
        path = ROOT / "results/local" / source / "predictions.local.json"
        if digest(path) != pins[pin + "_predictions"]:
            raise ValueError("Source proposals changed")
        saved = read(path)
        sets[name] = (groups, manifest, reviews, saved["0"] if pin == "historical" else saved)

    tuning = sets["december_11"][0]["tuning"]
    scores = output / "tuning.local.json"
    if not args.rescore:
        import torch

        torch.set_num_threads(4)
        model = FrozenEncoder("0")
        state = torch.load(weights, weights_only=True, map_location="cpu")
        head = torch.nn.Linear(state["weight"].shape[1], len(CROP_CLASSES))
        head.load_state_dict(state)
        head.eval()
        features = embed_crops(model, [(r["path"], r["box"]) for r in tuning], "0")
        with torch.no_grad():
            values = head(features).softmax(1)[:, CROP_CLASSES.index("autorickshaw")].tolist()
        output.mkdir()
        scores.write_text(json.dumps(values) + "\n")
    rule = midpoint([r["label"] for r in tuning], read(scores))
    cutoff = rule["cutoff"]
    negative = base / "negative_scores.local.json"
    if digest(negative) != receipt["negative_check"]["scores_sha256"]:
        raise ValueError("Control scores changed")
    control = read(negative)["current"]
    counts = {str(t): sum(label == "autorickshaw" and p >= t for label, p in control)
              for t in (receipt["settings"]["cutoff"], cutoff)}
    result = {"input_sha256": pins, "base_sha256": digest(base / "aggregate.json"),
              "source_sha256": digest(Path(__file__)), "tuning_sha256": digest(scores),
              "tuning_midpoint": rule, "control_crops": len(control), "control_false_accepts": counts,
              "promotion": "retain_coco", "development": {}}
    for name, (groups, manifest, reviews, saved) in sets.items():
        path = output / f"{name}.predictions.local.json"
        if not args.rescore:
            labels = candidate(model, head, groups["holdout"], saved["coco"], cutoff, "0")
            predictions = advisory_predictions(saved["coco"], labels)
            path.write_text(json.dumps(predictions, indent=2) + "\n")
        summary = summarize(manifest, reviews, saved, read(path), cutoff)
        summary["prediction_sha256"] = digest(path)
        result["development"][name] = summary
    path = output / "aggregate.json"
    if args.rescore:
        if read(path) != result:
            raise ValueError("Midpoint scores changed")
        print("Midpoint receipt reproduced")
    else:
        path.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
