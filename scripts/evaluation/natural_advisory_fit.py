"""Reviewed natural occlusions and disjoint negative crop diagnostics."""

from collections import Counter
import json
from pathlib import Path

from scripts.evaluation.audit_advisory_fit import INTAKE, conflicts
from scripts.evaluation.evaluate_three_wheeler_promotion import SOURCE_REVISION, audit_splits, digest, read


# Private intake numbers fixed by visual review before training.
REVIEWS = (
    ("indian_advisory_real_v2", "cc2da345ff32407edc31786e60f018f5eca76278dd94fbfc74a65790d66c98c2",
     {"occluded": [1, 2, 5, 8], "car": [14, 16, 18, 19, 20, 21, 23], "negative": [15, 17, 22, 24]}),
    ("indian_advisory_alt_v2", "e5ca0bde2d58098a935b46b5750fadb0e0225a323bc2780aec1086943435d41f",
     {"car": [20], "negative": [21]}),
    ("indian_advisory_night_fit_v1", INTAKE, {"repeat": [24]}),
)


def checked_crop(row, folder, role):
    from PIL import Image

    path = folder / row["image"]
    if digest(path) != row["image_sha256"]:
        raise ValueError("Reviewed crop source changed")
    with Image.open(path) as image:
        box = [v / scale for v, scale in zip(row["publisher_box_px"], image.size * 2, strict=True)]
    if not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise ValueError("Invalid reviewed crop bounds")
    label = "autorickshaw" if role in ("occluded", "repeat") else "car"
    return dict(row, path=path, label=label, box=box)


def add_reviewed(groups, gps_path, root, extension, traces):
    gps = read(gps_path)
    history = []
    for name, pin in extension["legacy_sha256"].items():
        folder = root / "datasets" / name
        manifest = next(p for p in (folder / "manifest.json", folder / "intake.json")
                        if p.exists() and digest(p) == pin)
        history.extend(read(manifest)["frames"])
    counts, exclusions = Counter(), Counter()
    pins, controls, additions = {}, [], []
    for name, pin, roles in REVIEWS:
        folder = root / "datasets" / name
        intake = folder / "intake.json"
        if digest(intake) != pin or read(intake)["source_revision"] != SOURCE_REVISION:
            raise ValueError("Review intake changed")
        pins[name] = pin
        rows = {r["number"]: r for r in read(intake)["frames"]}
        for role, numbers in roles.items():
            for number in numbers:
                row = checked_crop(rows[number], folder, role)
                flags = conflicts(row, history, gps) - {"unverified"}
                fit_flags = conflicts(row, groups["train"], gps)
                if role == "repeat":
                    if "clip" not in fit_flags or "content" in fit_flags:
                        raise ValueError("Expected a distinct frame within an existing training clip")
                else:
                    flags.update(fit_flags)
                if flags:
                    exclusions.update(flags)
                    continue
                if conflicts(row, controls + additions, gps) & {"clip", "content"}:
                    raise ValueError("Duplicate reviewed sample")
                traces[row["clip_id"]] = gps[row["clip_id"]]
                (controls if role == "negative" else additions).append(row)
                counts[row["lighting"] + "_" + role] += 1
    groups["train"].extend(additions)
    extension["natural"] = {
        "source_sha256": digest(Path(__file__)), "intakes": pins, "counts": counts,
        "known_conflicts": exclusions, "legacy_route_coverage": "partial",
        "negative_split": audit_splits({**groups, "holdout": controls}, traces),
    }
    return controls


def negative_summary(rows, scores, thresholds):
    result = {}
    for name, cutoff in thresholds.items():
        counts = {}
        for row, (label, score) in zip(rows, scores[name], strict=True):
            if row["label"] != "car":
                raise ValueError("Expected a reviewed car control")
            group = counts.setdefault(row["lighting"], {"crops": 0, "false_accepts": 0})
            group["crops"] += 1
            if label == "autorickshaw" and cutoff is not None and score >= cutoff:
                group["false_accepts"] += 1
        result[name] = counts
    return result


def compare_negatives(model, head, controls, device, cutoff, root, output):
    import torch
    from scripts.training.run_truck_confusion_pilot import classify

    path = root / "results/local/advisory_night_fit_v1/crop_head.pt"
    prior = read(root / "results/research/20261213/advisory_night_fit_v1.json")
    if digest(path) != prior["model_sha256"]["advisory_crop_head"]:
        raise ValueError("Previous head changed")
    previous = torch.nn.Linear(head.in_features, head.out_features)
    previous.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
    crops = [(r["path"], r["box"]) for r in controls]
    scores = {name: classify(model, candidate, crops, device)
              for name, candidate in (("previous", previous.eval()), ("current", head))}
    thresholds = {"previous": prior["settings"]["cutoff"], "current": cutoff}
    record = output / "negative_scores.local.json"
    record.write_text(json.dumps(scores, indent=2) + "\n")
    return {"thresholds": thresholds, "previous_head_sha256": digest(path),
            "scores_sha256": digest(record), "counts": negative_summary(controls, scores, thresholds)}
