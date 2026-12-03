"""Materialize evaluation inputs that exclude images and known groups seen in training."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory

import yaml

from scripts.check_dataset_setup import IMAGE_SUFFIXES, read_manifest, resolve_config_base, resolve_target, split_values
from scripts.evaluation.compare_human_detection import load_annotation


ROOT = Path(__file__).resolve().parents[2]
SEW_SESSION = re.compile(r"Dataset_(\d{4}(?:-\d{2}){5})", re.IGNORECASE)
ROAD_CLIP = re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})_")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def select_unseen(candidates, history):
    hashes = {digest(path) for path, _ in history}
    groups = {group for _, group in history if group}
    seen = set()
    kept, excluded = [], []
    for path, group in candidates:
        image_hash = digest(path)
        if image_hash in hashes:
            excluded.append((path, "training_image"))
        elif group and group in groups:
            excluded.append((path, "training_group"))
        elif image_hash in seen:
            excluded.append((path, "repeated_image"))
        else:
            kept.append((path, group))
            seen.add(image_hash)
    return kept, excluded


def project_crop_boxes(boxes, crop):
    left, top, right, bottom = crop
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        raise ValueError("Invalid crop")
    labels = []
    for label, (x1, y1, x2, y2) in boxes:
        x1, y1 = max(x1, left), max(y1, top)
        x2, y2 = min(x2, right), min(y2, bottom)
        if x2 > x1 and y2 > y1:
            labels.append((label, ((x1 + x2 - 2 * left) / (2 * width),
                                   (y1 + y2 - 2 * top) / (2 * height),
                                   (x2 - x1) / width, (y2 - y1) / height)))
    return labels


def split_paths(config, split, root):
    data = yaml.safe_load(config.read_bytes())
    base = resolve_config_base(data, config, root)
    paths = []
    for entry in split_values(data.get(split)):
        target = resolve_target(entry, base)
        if target.is_dir():
            paths.extend(sorted(path for path in target.rglob("*")
                                if path.suffix.lower() in IMAGE_SUFFIXES and path.is_file()))
        elif target.is_file() and target.suffix == ".txt":
            listed, error = read_manifest(target)
            if error:
                raise ValueError(f"Unreadable image manifest: {target}")
            paths.extend(listed)
        elif target.is_file() and target.suffix.lower() in IMAGE_SUFFIXES:
            paths.append(target)
        else:
            raise FileNotFoundError(target)
    if not paths or any(not path.is_file() for path in paths):
        raise ValueError(f"Unavailable {split} images in {config}")
    return paths


def group_from_path(path, pattern):
    match = pattern.search(path.name) or pattern.search(path.resolve().as_posix())
    return match[1] if match else None


def training_inputs(root):
    configs = set()
    for path in (root / "runs").rglob("args.yaml"):
        args = yaml.safe_load(path.read_bytes())
        if args.get("mode") == "train":
            configs.add((root / args["data"]).resolve())
    images = set()
    for config in sorted(configs):
        images.update(path.resolve() for path in split_paths(config, "train", root))
    if not images:
        raise ValueError("No recorded training cohort")
    return sorted(images), sorted(configs)


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2) + "\n")


def yolo_rows(boxes):
    return "".join(f"{label} " + " ".join(f"{v:.9f}" for v in coords) + "\n"
                   for label, coords in boxes)


def export_sew(data, root, history, destination):
    originals = split_paths(data / "sew_eval.yaml", "val", root)
    candidates = [(path, group_from_path(path, SEW_SESSION)) for path in originals]
    baseline = [(path, group_from_path(path, SEW_SESSION)) for path in history]
    grouped, excluded = select_unseen(candidates, baseline)
    kept = [(path, group) for path, group in grouped if group]
    excluded += [(path, "unknown_session") for path, group in grouped if not group]
    role = "recorded session and image disjoint"
    if not kept:
        raise ValueError("No candidate SEW recording is disjoint from recorded training sessions")
    destination.mkdir()
    images = destination / "images"
    labels = destination / "labels"
    images.mkdir()
    labels.mkdir()
    frames = []
    for path, group in kept:
        original_label = path.parent.parent / "labels" / path.with_suffix(".txt").name
        if not original_label.is_file():
            raise FileNotFoundError(original_label)
        target = images / path.name
        target.symlink_to(path.resolve())
        (labels / original_label.name).symlink_to(original_label.resolve())
        frames.append({"image": target.relative_to(destination).as_posix(), "source": str(path),
                       "image_sha256": digest(path), "annotation_sha256": digest(original_label),
                       "group": group_from_path(path, SEW_SESSION)})
    (destination / "eval_images.txt").write_text("".join("./" + row["image"] + "\n" for row in frames))
    (destination / "data.yaml").write_text("train: null\nval: images\nnames: [person]\n")
    write_json(destination / "manifest.json", {"scope": role, "frames": frames, "exclusions": [
        {"source": str(path), "reason": why} for path, why in excluded]})
    return {"scope": role, "images": len(frames), "groups": len({r["group"] for r in frames if r["group"]}),
            "excluded": dict(Counter(reason for _, reason in excluded))}


def export_road(data, history, destination, tuning_groups=()):
    source = data / "indian_manual_eval_v1"
    with (source / "manifest.csv").open(newline="") as file:
        reader = csv.DictReader(file)
        fields = reader.fieldnames
        rows = {source / r["relative_image_path"]: r for r in reader}
    candidates = [(image, row["clip_id"]) for image, row in rows.items()]
    baseline = [(path, group_from_path(path, ROAD_CLIP)) for path in history]
    kept, excluded = select_unseen(candidates, baseline)
    excluded.extend((path, "tuning_group") for path, clip in kept if clip in tuning_groups)
    kept = [(path, clip) for path, clip in kept if clip not in tuning_groups]
    destination.mkdir()
    (destination / "images").mkdir()
    (destination / "manual_annotations").mkdir()
    annotations = {}
    frames = []
    for image, clip in kept:
        annotation = source / "manual_annotations" / (image.stem + ".json")
        annotations[image] = load_annotation(annotation)
        target = destination / "images" / image.name
        target.symlink_to(image.resolve())
        (destination / "manual_annotations" / annotation.name).symlink_to(annotation.resolve())
        row = dict(rows[image], relative_image_path=target.relative_to(destination).as_posix())
        frames.append(row)
    with (destination / "manifest.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(frames)
    write_json(destination / "protection.json", {"scope": "historical development, checked against recorded training",
        "excluded": [{"source": str(path), "reason": why} for path, why in excluded]})
    return kept, annotations, dict(Counter(reason for _, reason in excluded))


def split_tuning_groups(candidates, minimum=59):
    selected_groups = set()
    frame_count = 0
    by_group = Counter(clip for _, clip in candidates)
    for _, clip in candidates:
        if clip not in selected_groups and frame_count < minimum:
            selected_groups.add(clip)
            frame_count += by_group[clip]
    tuning = [(path, clip) for path, clip in candidates if clip in selected_groups]
    comparison = [(path, clip) for path, clip in candidates if clip not in selected_groups]
    if len(tuning) < minimum or not comparison:
        raise ValueError("Insufficient reviewed groups for separate tuning and comparison")
    return tuning, comparison


def export_road_tuning(data, root, tuning, annotations, destination):
    train_config = data / "indian_road_manual280_clean_v1/data.yaml"
    train = split_paths(train_config, "train", root)
    manifest = []
    for split in ("train", "val"):
        (destination / "images" / split).mkdir(parents=True)
        (destination / "labels" / split).mkdir(parents=True)
    for image in train:
        yolo = image.parent.parent.parent / "labels/train" / (image.stem + ".txt")
        if not yolo.is_file():
            raise FileNotFoundError(yolo)
        (destination / "images/train" / image.name).symlink_to(image.resolve())
        (destination / "labels/train" / yolo.name).symlink_to(yolo.resolve())
    for image, clip in tuning:
        (destination / "images/val" / image.name).symlink_to(image.resolve())
        boxes = project_crop_boxes([(r["class_id"], r["box"]) for r in annotations[image]], (0, 0, 1, 1))
        label = destination / "labels/val" / (image.stem + ".txt")
        label.write_text(yolo_rows(boxes))
        manifest.append({"image": image.name, "image_sha256": digest(image), "clip_id": clip, "label_sha256": digest(label)})
    (destination / "data.yaml").write_text("train: images/train\nval: images/val\nnames: [person, rider]\n")
    write_json(destination / "validation_manifest.json", {"scope": "development tuning", "frames": manifest})
    return {"training_images": len(train), "tuning_images": len(tuning), "tuning_clips": len({clip for _, clip in tuning})}


def repair_sew_session_yamls(sew, backup):
    changes = []
    for config in sorted(sew.glob("*/data.yaml")):
        raw = config.read_bytes()
        data = yaml.safe_load(raw)
        archived = f"/tmp/sew_session_eval_v1/{config.parent.name}"
        if data.get("path") != archived or data.get("train") != "images" or data.get("val") != "images":
            continue
        if not (config.parent / "images").is_dir() or not (config.parent / "labels").is_dir():
            raise ValueError(f"Session image or label directory is unavailable: {config.parent.name}")
        changes.append((config, raw, {"train": None, "val": "images", "names": data["names"]}))
    if not changes:
        return 0

    for config, raw, _ in changes:
        saved = backup / config.relative_to(sew)
        saved.parent.mkdir(parents=True, exist_ok=True)
        try:
            with saved.open("xb") as archive:
                archive.write(raw)
        except FileExistsError:
            if saved.read_bytes() != raw:
                raise ValueError(f"Original session YAML differs from the backup: {config}")
    for config, raw, replacement in changes:
        if config.read_bytes() != raw:
            raise ValueError(f"Session YAML changed while backing it up: {config}")
        with NamedTemporaryFile(mode="w", dir=config.parent, encoding="utf-8", delete=False) as staged:
            yaml.safe_dump(replacement, staged, sort_keys=False)
        temporary = Path(staged.name)
        try:
            temporary.replace(config)
        finally:
            temporary.unlink(missing_ok=True)
    return len(changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repair-sew-session-yamls", action="store_true",
                        help="Fix archived evaluation YAMLs in place and save their originals to --output")
    args = parser.parse_args()
    root = args.root.resolve()
    data = root / "datasets"
    output = args.output.resolve()
    if not output.is_relative_to(data):
        raise ValueError("Use a new directory under datasets")
    if args.repair_sew_session_yamls:
        print(f"Repaired {repair_sew_session_yamls(data / 'sew', output)} evaluation YAMLs")
        return
    history, configs = training_inputs(root)
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent, prefix=".split-repair-") as tmp:
        staging = Path(tmp) / "split"
        staging.mkdir()
        road, boxes, excluded = export_road(data, history, staging / "road_development")
        tuning, comparison = split_tuning_groups(road)
        comparison_rows, _, comparison_exclusions = export_road(
            data, history, staging / "road_comparison", {clip for _, clip in tuning})
        if comparison_rows != comparison:
            raise ValueError("Comparison split changed during export")
        report = {"training_history_images": len(history),
                  "training_configs": [{"path": str(path), "sha256": digest(path)} for path in configs],
                  "road_development": {"images": len(road), "excluded": excluded},
                  "road_comparison": {"images": len(comparison), "excluded": comparison_exclusions},
                  "road_tuning": export_road_tuning(data, root, tuning, boxes, staging / "road_manual280"),
                  "sew": export_sew(data, root, history, staging / "sew_development")}
        write_json(staging / "report.json", report)
        staging.rename(output)
    print(json.dumps({key: value for key, value in report.items() if key != "training_configs"}, indent=2))


if __name__ == "__main__":
    main()
