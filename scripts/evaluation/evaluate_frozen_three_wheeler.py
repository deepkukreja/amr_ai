"""Compare the sealed COCO reference and previously tuned crop head on one device."""

import argparse
from collections import Counter
import json
from pathlib import Path
import platform
from time import perf_counter

from scripts.evaluation.diagnose_three_wheeler_errors import analyze
from scripts.evaluation.evaluate_three_wheeler_promotion import (
    CLASSES, COCO_IDS, CUTOFFS, MIN_HEIGHT, SOURCE_REVISION, TARGET,
    audit_splits, baseline, candidate, decision, digest, frozen_inputs, geometry_reference, read,
)
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names
from scripts.training.run_truck_confusion_pilot import CROP_CLASSES, DETECT_SETTINGS, EMBED_SETTINGS


PREVIOUS_REPORT = ROOT / "results/research/20261206/three_wheeler_promotion_v1.json"
RESERVE_REPORT = ROOT / "results/research/20261211/three_wheeler_followup_v1.json"


def verify_pins(previous, previous_hashes, reserve, freeze_sha, freeze_hashes, model_hashes, detector):
    if previous["source_revision"] != SOURCE_REVISION or previous["inputs_sha256"] != previous_hashes:
        raise ValueError("Previously tuned candidate inputs differ from the recorded fit")
    if (reserve["source_revision"] != SOURCE_REVISION or reserve["freeze_sha256"] != freeze_sha
            or reserve["bound_inputs"] != freeze_hashes):
        raise ValueError("Fresh reserve differs from the published seal")
    if previous["model_sha256"] != model_hashes:
        raise ValueError("Model checkpoint fingerprints differ from the pinned run")
    settings = previous["settings"]
    if (settings["detector"] != detector or settings["embed"] != EMBED_SETTINGS
            or settings["minimum_height"] != MIN_HEIGHT or settings["threshold"] not in CUTOFFS):
        raise ValueError("Model protocol differs from the tuned run")
    return settings["threshold"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous_freeze", type=Path)
    parser.add_argument("fresh_freeze", type=Path)
    parser.add_argument("crop_head", type=Path)
    parser.add_argument("output", type=Path, help="New local run directory")
    parser.add_argument("--device", choices=("cpu", "0"), default="0")
    args = parser.parse_args()
    previous_path, fresh_path = args.previous_freeze.resolve(), args.fresh_freeze.resolve()
    original, _, _, previous_hashes, _ = frozen_inputs(previous_path)
    fresh, manifest, reviews, freeze_hashes, _ = frozen_inputs(fresh_path)
    reserve = read(RESERVE_REPORT)["followup_frozen_evidence"]
    clips_by_condition = Counter(r["timeofday"] for r in fresh["holdout"])
    if clips_by_condition != reserve["starting_protocol_split_counts"]["holdout"]:
        raise ValueError("Fresh reserve condition counts differ from the published seal")

    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)
    model_hashes = {"coco_yolo26s": digest(profile.checkpoint), "research_crop_head": digest(args.crop_head)}
    detector = {**DETECT_SETTINGS, "profile": profile.id, "selected_coco_ids": list(profile.names),
                "quantize": None}
    freeze_sha = digest(fresh_path)
    cutoff = verify_pins(read(PREVIOUS_REPORT), previous_hashes, reserve, freeze_sha, freeze_hashes,
                         model_hashes, detector)
    old_tracks = read(previous_path.parent / "provenance.json")["gps"]
    fresh_tracks = read(fresh_path.parent / "provenance.json")["gps"]
    split = audit_splits({**original, "holdout": fresh["holdout"]}, {**fresh_tracks, **old_tracks})

    import torch
    import ultralytics
    from ultralytics import YOLO

    if args.device == "0" and not torch.cuda.is_available():
        raise RuntimeError("The requested CUDA device is unavailable")
    torch.set_num_threads(4)
    weights = torch.load(args.crop_head, map_location="cpu", weights_only=True)
    head = torch.nn.Linear(weights["weight"].shape[1], len(CROP_CLASSES))
    head.load_state_dict(weights)
    head.eval()
    model = YOLO(str(profile.checkpoint))
    validate_model_names(profile, model.names)
    embed_model = YOLO(str(profile.checkpoint))
    args.output.mkdir(parents=True)

    rows = fresh["holdout"]
    start = perf_counter()
    reference, detector_median_ms = baseline(model, rows, args.device, profile)
    decoded_detector_s = perf_counter() - start
    start = perf_counter()
    proposed = candidate(embed_model, head, rows, reference, cutoff, args.device)
    advisory_s = perf_counter() - start
    if any([p["box"] for p in reference[k]] != [p["box"] for p in proposed[k]] for k in reference):
        raise RuntimeError("Candidate changed detector geometry")

    control = score_reserve(manifest, reviews, reference, set(COCO_IDS.values()),
                            classes=CLASSES, minimum_prediction_height=MIN_HEIGHT)
    tuned = score_reserve(manifest, reviews, proposed, set(CLASSES),
                          classes=CLASSES, minimum_prediction_height=MIN_HEIGHT)
    target_clips = sum(any(b["label"] == TARGET for b in r["boxes"]) for r in reviews.values())
    private = args.output / "predictions.local.json"
    private.write_text(json.dumps({"coco": reference, "candidate": proposed}, indent=2) + "\n")
    report = {
        "source_revision": SOURCE_REVISION,
        "fresh_freeze_sha256": freeze_sha, "fresh_inputs_sha256": freeze_hashes,
        "prior_fit_inputs_sha256": previous_hashes,
        "prior_model_record_sha256": digest(PREVIOUS_REPORT), "reserve_record_sha256": digest(RESERVE_REPORT),
        "evaluator_sha256": digest(Path(__file__)), "predictions_sha256": digest(private),
        "model_sha256": model_hashes,
        "clips_by_condition": dict(clips_by_condition), "target_positive_clips": target_clips,
        "candidate_fit_clips": len(original["train"]), "candidate_tuning_clips": len(original["tuning"]),
        "actual_fit_to_holdout_audit": split,
        "settings": {"detector": detector, "embed": EMBED_SETTINGS, "classifier_threshold": cutoff,
                     "classifier_output_order": CROP_CLASSES, "minimum_height": MIN_HEIGHT,
                     "coco_scored_ids": COCO_IDS, "geometry_unchanged": True},
        "runtime": {"device": args.device, "python": platform.python_version(), "torch": torch.__version__,
                    "ultralytics": ultralytics.__version__, "cuda_build": torch.version.cuda,
                    "gpu": torch.cuda.get_device_name(0) if args.device == "0" else None,
                    "median_detector_inference_ms_after_first_frame": detector_median_ms,
                    "decode_and_detection_wall_s": decoded_detector_s,
                    "candidate_extra_wall_s": advisory_s},
        "coco": control, "candidate": tuned,
        "target_localized_by_coco": geometry_reference(manifest, reviews, reference),
        "target_error_audit": analyze(manifest, reviews, reference, proposed),
        "promotion": decision(control, tuned, target_clips),
    }
    (args.output / "aggregate.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
