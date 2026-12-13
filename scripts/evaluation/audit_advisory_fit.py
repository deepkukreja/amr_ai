"""Audit reviewed training additions against the pinned 2701a19 cohorts."""

from collections import Counter
from pathlib import Path

from scripts.evaluation.evaluate_three_wheeler_promotion import (
    SOURCE_REVISION, digest, distance_m, read, sequence_gap_ms,
)

INTAKE = "66879341527eb1f5d388d23d9aa6691cde71cbc87eef25f9b892fdadf3133cf8"
# One visually accepted publisher crop per source clip, indexed in the pinned private intake.
REVIEWED = (1, 5, 19, 25, 34, 37, 38, 39, 40, 42)


def conflicts(row, previous, gps):
    reasons = set()
    for other in previous:
        if row["image_sha256"] in (other["image_sha256"], other.get("source_sha256")):
            reasons.add("content")
        if row["clip_id"] == other["clip_id"]:
            reasons.add("clip")
        a, b = gps.get(row["clip_id"], []), gps.get(other["clip_id"], [])
        if min(len(a), len(b)) < 5:
            reasons.add("unverified")
            continue
        if sequence_gap_ms(a, b) < 120000:
            reasons.add("sequence")
        if any(distance_m(p, q) < 150 for p in a for q in b):
            reasons.add("route")
    return reasons


def extend(groups, folder, gps_path, root):
    from PIL import Image

    intake = folder / "intake.json"
    if digest(intake) != INTAKE or read(intake)["source_revision"] != SOURCE_REVISION:
        raise ValueError("Unexpected training intake")
    gps = read(gps_path)
    report = read(root / "results/research/20261204/indian_vehicle_detector_night_v1.json")
    cohorts = {k: v["input_sha256"]["manifest"] for k, v in report["evaluation"].items()}
    cohorts["indian_road_vehicle_night_augmented_v1"] = report["fit"]["dataset_manifest_sha256"]
    cohorts["indian_road_vehicle_detector_3w_expanded_v1"] = report["prior_fit"]["dataset_manifest_sha256"]
    history = {}
    for name, pin in cohorts.items():
        folder_old = root / "datasets" / name
        path = next(p for p in (folder_old / "manifest.json", folder_old / "intake.json")
                    if p.exists() and digest(p) == pin)
        history[name] = read(path)["frames"]
    history["current_fit"] = list(groups["train"])
    counts = {k: Counter() for k in history}
    rows = {r["number"]: r for r in read(intake)["frames"]}
    accepted = []
    for number in REVIEWED:
        row = rows[number]
        path = folder / row["image"]
        if digest(path) != row["image_sha256"]:
            raise ValueError("Training image changed")
        flags = set()
        for key, cohort in history.items():
            issues = conflicts(row, cohort, gps)
            counts[key].update(issues)
            flags.update(issues)
        if flags - {"unverified"}:
            continue
        if conflicts(row, accepted, gps) & {"clip", "content"}:
            raise ValueError("Repeated extension sample")
        with Image.open(path) as image:
            box = [v / scale for v, scale in zip(row["publisher_box_px"], image.size * 2, strict=True)]
        if not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            raise ValueError("Invalid training crop")
        accepted.append(dict(row, path=path, box=box, label="autorickshaw"))
    if not accepted:
        raise ValueError("No additional independent training clips")
    groups["train"].extend(accepted)
    return {r["clip_id"]: gps[r["clip_id"]] for r in accepted}, {
        "intake_sha256": INTAKE, "gps_sha256": digest(gps_path), "audit_sha256": digest(Path(__file__)),
        "legacy_sha256": cohorts, "reviewed": len(REVIEWED), "overlap_counts": counts,
        "added": Counter(r["lighting"] for r in accepted),
        "missing_legacy_trace_clips": {k: len({r["clip_id"] for r in v if len(gps.get(r["clip_id"], [])) < 5})
                                       for k, v in history.items()},
    }


def partial_views(rows):
    """Retain full views and two training-only views with one fifth hidden."""
    crops, labels = [], []
    for row in rows:
        x, y, right, bottom = row["box"]
        edge = (right - x) / 5
        for box in (row["box"], [x + edge, y, right, bottom], [x, y, right - edge, bottom]):
            crops.append((row["path"], box))
            labels.append(row["label"])
    return crops, labels
