"""Regenerate historical SEW crop labels from verified parent-image coordinates."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.check_dataset_setup import IMAGE_SUFFIXES
from scripts.data.repair_perception_splits import ROOT, digest, project_crop_boxes, yolo_rows


PARENTS = {"cloudy": "sew_cloudy_person_only", "rain": "sew_rain_person_only", "sunny": "sew_sunny_person"}
RAIN_VARIANTS = ("sew_rain_adaptation", "torwic_rain_adapt_v1")


def pixel_boxes(label_file, width, height):
    for line in label_file.read_text().splitlines():
        if not line.strip():
            continue
        label, *coords = line.split()
        x, y, w, h = map(float, coords)
        yield int(label), ((x - w / 2) * width, (y - h / 2) * height,
                           (x + w / 2) * width, (y + h / 2) * height)


def match_crop(parent, crop):
    import cv2
    import numpy as np

    if parent is None or crop is None:
        raise ValueError("Unreadable source or crop")
    height, width = crop.shape
    if height > parent.shape[0] or width > parent.shape[1]:
        raise ValueError("Crop is larger than the parent")
    response = cv2.matchTemplate(parent, crop, cv2.TM_CCOEFF_NORMED)
    _, score, _, (left, top) = cv2.minMaxLoc(response)
    best = parent[top:top + height, left:left + width]
    mismatch = np.abs(best.astype(np.int16) - crop).mean()
    response[max(0, top - 3):top + 4, max(0, left - 3):left + 4] = -1
    if score < .995 or mismatch > 3 or response.max() >= score - .001:
        raise ValueError("Original crop location could not be verified")
    return (left, top, left + width, top + height), score


def repair_person_crops(data, out):
    import cv2

    old = data / "sew_person_adaptation"
    images, labels = out / "images", out / "labels"
    images.mkdir(parents=True)
    labels.mkdir()
    accepted, rejected = [], []
    parents = {}
    for path in sorted((old / "images").glob("*.jpg")):
        condition, prefix, frame, _ = path.stem.split("_")
        if condition != prefix or condition not in PARENTS:
            raise ValueError(f"Unknown legacy crop pattern: {path.name}")
        source = data / PARENTS[condition]
        parent = source / "images" / f"{condition}_{frame}.jpg"
        original_label = source / "labels" / f"{condition}_{frame}.txt"
        try:
            if parent not in parents:
                parents[parent] = cv2.imread(str(parent), cv2.IMREAD_GRAYSCALE)
            original = parents[parent]
            crop = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            rect, score = match_crop(original, crop)
            height, width = original.shape
            corrected = project_crop_boxes(pixel_boxes(original_label, width, height), rect)
            if not corrected:
                raise ValueError("No reviewed source box intersects this crop")
        except (OSError, ValueError) as exc:
            rejected.append({"image": path.name, "reason": str(exc)})
            continue
        (images / path.name).symlink_to(path.resolve())
        label = labels / f"{path.stem}.txt"
        label.write_text(yolo_rows(corrected))
        accepted.append({"image": path.name, "parent": str(parent), "parent_sha256": digest(parent),
                         "source_label_sha256": digest(original_label), "crop_sha256": digest(path),
                         "label_sha256": digest(label), "crop_xyxy": rect, "match": round(score, 7)})
    return {"scope": "repaired crops. Separate by parent recording before training",
            "frames": accepted, "unresolved": rejected}


def repair_boundary_roundoff(label_file, image):
    from PIL import Image

    with Image.open(image) as pictured:
        width, height = pictured.size
    boxes = list(pixel_boxes(label_file, width, height))
    corrected = any(max(-x1 / width, -y1 / height, (x2 - width) / width, (y2 - height) / height) > 1e-5
                    for _, (x1, y1, x2, y2) in boxes)
    if not corrected:
        return None
    for _, (x1, y1, x2, y2) in boxes:
        if max(-x1, -y1, x2 - width, y2 - height) > .5:
            raise ValueError(f"Boundary error requires a source crop: {label_file.name}")
    clipped = project_crop_boxes(boxes, (0, 0, width, height))
    if len(clipped) != len(boxes):
        raise ValueError(f"Boundary correction lost a box: {label_file.name}")
    return yolo_rows(clipped)


def repair_rain_variant(source, out):
    patched = []
    images = {}
    for path in source.rglob("*"):
        rel = path.relative_to(source)
        if "images" not in rel.parts or path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file():
            continue
        i = rel.parts.index("images")
        label = Path(*rel.parts[:i], "labels", *rel.parts[i + 1:]).with_suffix(".txt")
        images[label] = path
        link = out / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(path.resolve())
    for rel, image in images.items():
        source_label = source / rel
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        updated = repair_boundary_roundoff(source_label, image)
        if updated is None:
            target.symlink_to(source_label.resolve())
        else:
            target.write_text(updated)
            patched.append(rel.as_posix())
    config = source / "data.yaml"
    if config.is_file():
        import yaml

        parsed = yaml.safe_load(config.read_text())
        parsed.pop("path", None)
        (out / "data.yaml").write_text(yaml.safe_dump(parsed, sort_keys=False))
    return patched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = ROOT / "datasets"
    out = args.output.resolve()
    if not out.is_relative_to(data):
        raise ValueError("Use a new directory under datasets")
    import cv2

    cv2.setNumThreads(2)
    if out.exists():
        raise FileExistsError(out)
    with TemporaryDirectory(dir=out.parent, prefix=".sew-crop-repair-") as tmp:
        staging = Path(tmp) / "crops"
        report = repair_person_crops(data, staging / "person_crops")
        report["roundoff_corrections"] = {
            name: repair_rain_variant(data / name, staging / name) for name in RAIN_VARIANTS}
        (staging / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
        staging.rename(out)
    print(json.dumps({"regenerated": len(report["frames"]), "unresolved": len(report["unresolved"]),
                      "roundoff_corrections": report["roundoff_corrections"]}, indent=2))


if __name__ == "__main__":
    main()
