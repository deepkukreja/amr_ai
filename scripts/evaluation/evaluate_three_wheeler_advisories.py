"""Fit and evaluate three-wheeler advisories on previously scored development clips."""

import argparse
from collections import Counter
import json
from pathlib import Path
import platform
from time import perf_counter

from scripts.evaluation.compare_human_detection import score_boxes
from scripts.evaluation.diagnose_three_wheeler_errors import analyze
from scripts.evaluation.evaluate_three_wheeler_promotion import (
    CLASSES, COCO_IDS, CUTOFFS, MIN_HEIGHT, SOURCE_REVISION, TARGET,
    audit_splits, candidate, choose_threshold, digest, frozen_inputs, read,
)
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import (
    CROP_CLASSES, EMBED_SETTINGS, FIT_SETTINGS, classify, embed_crops, fit_head,
)


DUPLICATE_IOU = .85
PRIOR = ROOT / "results/research/20261206/three_wheeler_promotion_v1.json"
AUDIT = ROOT / "results/research/20261211/three_wheeler_followup_v1.json"
COMPARISON = ROOT / "results/research/20261212/three_wheeler_fixed_reserve_v1.json"


def collect_advisories(primary, classifications):
    """Keep stable references to proposals and suppress only duplicate target suggestions."""
    raw = []
    for index, (source, result) in enumerate(zip(primary, classifications, strict=True)):
        if source["box"] != result["box"]:
            raise ValueError("Advisory classification changed proposal geometry")
        if result["label"] == TARGET:
            raw.append({
                "label": TARGET, "box": list(source["box"]), "proposal_index": index,
                "source_label": source["label"], "classifier_score": result["classifier_score"],
            })
    return raw, suppress_duplicates(raw)


def suppress_duplicates(raw):
    selected = []
    for item in sorted(raw, key=lambda row: (-row["classifier_score"], row["proposal_index"])):
        if not any(score_boxes([earlier["box"]], [item["box"]], DUPLICATE_IOU)["tp"]
                   for earlier in selected):
            selected.append(item)
    return sorted(selected, key=lambda row: row["proposal_index"])


def scored(manifest, reviews, predictions, classes):
    return score_reserve(manifest, reviews, predictions, set(classes), classes=CLASSES,
                         minimum_prediction_height=MIN_HEIGHT)


def advisory_predictions(primary, classifications):
    raw, selected = {}, {}
    for key, predictions in primary.items():
        raw[key], selected[key] = collect_advisories(predictions, classifications[key])
    return {"primary": primary, "raw_advisories": raw, "advisories": selected}


def summarize(manifest, reviews, saved, predictions, cutoff):
    primary = predictions["primary"]
    raw, selected = predictions["raw_advisories"], predictions["advisories"]
    if primary != saved["coco"] or raw.keys() != primary.keys() or selected.keys() != primary.keys():
        raise ValueError("Stored primary predictions differ from the pinned COCO observations")
    for key, boxes in primary.items():
        positions = set()
        for item in raw[key]:
            index = item["proposal_index"]
            if index in positions or not 0 <= index < len(boxes):
                raise ValueError("Invalid advisory proposal reference")
            source = boxes[index]
            if (source["box"] != item["box"] or source["label"] != item["source_label"]
                    or source["label"] not in {"car", "truck"} or item["label"] != TARGET
                    or cutoff is None or not cutoff <= item["classifier_score"] <= 1):
                raise ValueError("Advisory differs from the pinned proposal or classifier cutoff")
            positions.add(index)
        if selected[key] != suppress_duplicates(raw[key]):
            raise ValueError("Stored advisories differ from the duplicate rule")
    # The scorer accepts a combined list. Persist the original observations and advisories separately.
    combined = {key: boxes + selected[key] for key, boxes in primary.items()}
    control = scored(manifest, reviews, primary, COCO_IDS.values())
    before = scored(manifest, reviews, saved["candidate"], CLASSES)
    raw_scores = scored(manifest, reviews, raw, (TARGET,))
    after = scored(manifest, reviews, combined, CLASSES)
    for group in ("classes", "lighting"):
        old = control[group]
        projected = after[group]
        if group == "classes":
            projected = {cls: projected[cls] for cls in old}
        else:
            projected = {light: {cls: projected[light][cls] for cls in rows} for light, rows in old.items()}
        if old != projected:
            raise RuntimeError("Advisory scoring changed primary class results")
    summary = {
        "clips_by_condition": dict(Counter(row["timeofday"] for row in manifest["frames"])),
        "coco": control, "previous_relabel": before, "raw_advisory_target": raw_scores, "new_advisory": after,
        "target_errors": analyze(manifest, reviews, primary, combined),
        "duplicate_suggestions_suppressed": sum(len(raw[k]) - len(selected[k]) for k in raw),
        "verified_primary_boxes": dict(Counter(
            row["label"] for boxes in primary.values() for row in boxes)),
    }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("historical_freeze", type=Path)
    parser.add_argument("expanded_freeze", type=Path)
    parser.add_argument("historical_predictions", type=Path)
    parser.add_argument("expanded_predictions", type=Path)
    parser.add_argument("output", type=Path, help="New local run directory")
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    parser.add_argument("--rescore", action="store_true", help="Verify and rescore saved outputs without inference")
    parser.add_argument("--extra-fit", type=Path)
    parser.add_argument("--gps", type=Path)
    parser.add_argument("--natural", action="store_true", help="Use reviewed real occlusions and negatives")
    parser.add_argument("--urban", action="store_true", help="Add independent night crops and DINOv2-S")
    args = parser.parse_args()
    if args.urban and not args.natural:
        parser.error("--urban requires --natural")
    if args.natural and not args.extra_fit:
        parser.error("--natural requires --extra-fit and --gps")
    if bool(args.extra_fit) != bool(args.gps):
        parser.error("--extra-fit and --gps must be supplied together")
    old_path, new_path = args.historical_freeze.resolve(), args.expanded_freeze.resolve()
    old_groups, old_manifest, old_reviews, old_hashes, _ = frozen_inputs(old_path)
    new_groups, new_manifest, new_reviews, new_hashes, new_split = frozen_inputs(new_path)
    prior, audit, comparison = read(PRIOR), read(AUDIT), read(COMPARISON)
    pins = {
        "historical_freeze": digest(old_path), "expanded_freeze": digest(new_path),
        "historical_predictions": digest(args.historical_predictions),
        "expanded_predictions": digest(args.expanded_predictions),
    }
    if (old_hashes != prior["inputs_sha256"]
            or new_hashes != comparison["fresh_inputs_sha256"]
            or pins["expanded_freeze"] != comparison["fresh_freeze_sha256"]
            or pins["historical_predictions"] != audit["historical_error_audit"]["input_sha256"]["predictions"]
            or pins["expanded_predictions"] != comparison["predictions_sha256"]):
        raise ValueError("Development reviews or saved predictions differ from their published anchors")
    old_baseline = read(args.historical_predictions)["0"]
    new_baseline = read(args.expanded_predictions)
    # Old and expanded reviews are exposed development records and never supply crop labels to the fit.
    traces = {**read(old_path.parent / "provenance.json")["gps"],
              **read(new_path.parent / "provenance.json")["gps"]}
    extension = None
    if args.extra_fit:
        from scripts.evaluation.audit_advisory_fit import extend, partial_views

        tracks, extension = extend(new_groups, args.extra_fit, args.gps, ROOT)
        traces.update(tracks)
        if args.natural:
            from scripts.evaluation.natural_advisory_fit import add_reviewed, compare_negatives, negative_summary

            controls = add_reviewed(new_groups, args.gps, ROOT, extension, traces)
        if args.urban:
            from scripts.evaluation.urban_advisory_fit import ENCODER, FrozenEncoder, extend_urban, urban_negatives

            extend_urban(new_groups, controls, ROOT, args.gps, traces, extension)
        new_split = audit_splits(new_groups, traces)
    historical_split = audit_splits({**new_groups, "holdout": old_groups["holdout"]}, traces)

    development = (
        ("december_06", old_groups, old_manifest, old_reviews, old_baseline),
        ("december_11", new_groups, new_manifest, new_reviews, new_baseline),
    )
    if args.rescore:
        aggregate = read(args.output / "aggregate.json")
        if (aggregate.get("extension") != extension
                or aggregate["input_sha256"] != pins or aggregate["source_sha256"] != digest(Path(__file__))
                or aggregate["model_sha256"]["advisory_crop_head"] != digest(args.output / "crop_head.pt")
                or aggregate["fit_to_december_06_audit"] != historical_split
                or aggregate["fit_to_december_11_audit"] != new_split):
            raise ValueError("Saved run pins differ from the evaluation inputs")
        cutoff = aggregate["settings"]["cutoff"]
        if args.natural:
            check = aggregate["negative_check"]
            scores = args.output / "negative_scores.local.json"
            if (digest(scores) != check["scores_sha256"] or check["thresholds"]["current"] != cutoff
                    or negative_summary(controls, read(scores), check["thresholds"]) != check["counts"]):
                raise ValueError("Negative diagnostic changed")
            print("Negative crops verified and rescored")
        for name, _, manifest, reviews, saved in development:
            path = args.output / f"{name}.predictions.local.json"
            recorded = aggregate["development"][name].copy()
            recorded.pop("advisory_wall_s")
            if recorded.pop("prediction_sha256") != digest(path):
                raise ValueError("Saved advisory predictions differ from the run receipt")
            if summarize(manifest, reviews, saved, read(path), cutoff) != recorded:
                raise ValueError("Saved prediction scores differ from the run receipt")
            print(f"{name} verified and rescored")
        return

    import torch
    import ultralytics
    from ultralytics import YOLO

    if args.device == "0" and not torch.cuda.is_available():
        raise RuntimeError("CUDA device unavailable")
    torch.set_num_threads(4)
    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    coco_hash = digest(profile.checkpoint)
    if coco_hash != comparison["model_sha256"]["coco_yolo26s"]:
        raise ValueError("Crop backbone differs from the stored proposal model")
    if args.urban:
        import transformers

        model = FrozenEncoder(args.device)
    else:
        model = YOLO(str(profile.checkpoint))
        validate_model_names(profile, model.names)
    training, tuning = new_groups["train"], new_groups["tuning"]
    for partition in (training, tuning):
        if {row["label"] for row in partition} != set(CROP_CLASSES):
            raise ValueError("Fit and tuning must cover the three reviewed crop classes")
    training_crops = [(r["path"], r["box"]) for r in training]
    labels = [r["label"] for r in training]
    if extension and not args.natural:
        training_crops, labels = partial_views(training)
    tuning_crops = [(r["path"], r["box"]) for r in tuning]
    args.output.mkdir(parents=True)
    start = perf_counter()
    head = fit_head(embed_crops(model, training_crops, args.device), labels)
    choices = classify(model, head, tuning_crops, args.device)
    cutoff = choose_threshold(tuning, choices)
    fit_and_tune_s = perf_counter() - start
    head_path = args.output / "crop_head.pt"
    torch.save(head.state_dict(), head_path)
    tuning_accepts = sum(label == "autorickshaw" and cutoff is not None and score >= cutoff
                         for label, score in choices)

    aggregate = {
        "extension": extension,
        "training_views": dict(Counter(labels)),
        "scope": "previously scored development comparisons",
        "source_revision": SOURCE_REVISION, "input_sha256": pins,
        "source_sha256": digest(Path(__file__)),
        "model_sha256": {"coco_yolo26s": coco_hash, "advisory_crop_head": digest(head_path)},
        "fit_labels": dict(Counter(r["label"] for r in training)),
        "tuning_labels": dict(Counter(r["label"] for r in tuning)), "accepted_tuning_crops": tuning_accepts,
        "fit_to_december_06_audit": historical_split, "fit_to_december_11_audit": new_split,
        "settings": {"fit": FIT_SETTINGS, "crop_embeddings": ENCODER if args.urban else EMBED_SETTINGS, "cutoffs": CUTOFFS,
                     "cutoff": cutoff, "advisory_duplicate_iou": DUPLICATE_IOU,
                     "minimum_height": MIN_HEIGHT, "detector_proposal_settings": prior["settings"]["detector"]},
        "runtime": {"device": args.device, "python": platform.python_version(), "torch": torch.__version__,
                    "ultralytics": ultralytics.__version__, "fit_and_tuning_wall_s": fit_and_tune_s,
                    "gpu": torch.cuda.get_device_name(0) if args.device == "0" else None},
        "development": {},
        "promotion": "retain_coco",
    }
    if args.natural:
        if args.urban:
            aggregate["runtime"]["transformers"] = transformers.__version__
        diagnostic = urban_negatives if args.urban else compare_negatives
        aggregate["negative_check"] = diagnostic(
            model, head, controls, args.device, cutoff, ROOT, args.output)
    for name, groups, manifest, reviews, saved in development:
        start = perf_counter()
        labels = candidate(model, head, groups["holdout"], saved["coco"], cutoff, args.device)
        predictions = advisory_predictions(saved["coco"], labels)
        elapsed = perf_counter() - start
        summary = summarize(manifest, reviews, saved, predictions, cutoff)
        path = args.output / f"{name}.predictions.local.json"
        path.write_text(json.dumps(predictions, indent=2) + "\n")
        summary["prediction_sha256"] = digest(path)
        summary["advisory_wall_s"] = elapsed
        aggregate["development"][name] = summary
    (args.output / "aggregate.json").write_text(json.dumps(aggregate, indent=2) + "\n")


if __name__ == "__main__":
    main()
