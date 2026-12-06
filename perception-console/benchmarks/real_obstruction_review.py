"""Review selected camera-registered A2D2 returns with and without a label."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
from urllib.request import urlopen

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import label as connected_labels

from check_grounded_labels import Case, detect_cases, hit
from grounded_labels import choose_hint


SOURCE_BUCKET = "https://audi-autonomous-driving-dataset.s3.eu-central-1.amazonaws.com/"
CAMERA_ID = "front_center"
MAX_SKEW_US = 100000
OUTDOOR_PHRASES = {
    "road barrier": "barrier",
    "construction barricade": "barrier",
    "concrete barrier": "barrier",
    "traffic cone": "cone",
    "plastic bag": "bag",
    "trash bag": "bag",
    "waste bin": "bin",
    "garbage container": "bin",
    "waste container": "bin",
    "dumpster": "bin",
    "pile of debris": "debris",
    "construction debris": "debris",
    "stack of building materials": "materials",
    "stack of concrete blocks": "materials",
    "stack of road sign bases": "materials",
    "shipping container": "container",
    "cardboard box": "box",
    "construction sign": "sign",
    "sign board": "sign",
    "traffic delineator": "delineator",
    "traffic bollard": "delineator",
    "person": "person",
    "vendor cart": "cart",
    "handcart": "cart",
    "car": "car",
    "bicycle": "bicycle",
}


def select_measured_surface(cloud, seed, image_size, camera_stamp):
    """Use only local 3D support and publisher-projected image coordinates."""
    pixels = np.column_stack((cloud["col"], cloud["row"]))
    points = np.asarray(cloud["points"])
    skew = np.abs(cloud["timestamp"] - camera_stamp)
    if points.shape != (len(pixels), 3) or skew.shape != (len(pixels),):
        raise ValueError("Inconsistent projected cloud arrays")
    ready = (np.isfinite(points).all(axis=1) & np.isfinite(pixels).all(axis=1)
             & (pixels >= 0).all(axis=1) & (pixels < image_size).all(axis=1)
             & (skew <= MAX_SKEW_US))
    image_distance = np.linalg.norm(pixels - seed, axis=1)
    nearby = np.flatnonzero(ready & (image_distance <= 28))
    if not len(nearby):
        return {"state": "no_nearby_return"}
    for anchor in nearby[np.argsort(image_distance[nearby])]:
        distance_m = np.linalg.norm(points - points[anchor], axis=1)
        keep = ready & (distance_m <= 0.70) & (image_distance <= 130)
        if len(np.unique(np.floor(pixels[keep]), axis=0)) >= 3:
            return {
                "state": "measured",
                "pixels": pixels[keep].round(2).tolist(),
                "anchor_m": points[anchor].round(3).tolist(),
                "max_abs_skew_us": int(skew[keep].max()),
            }
    return {"state": "insufficient_support"}


def paths_for(entry):
    scene, frame = entry["scene"], entry["frame"]
    stem = f"{scene.replace('_', '')}_{{}}_frontcenter_{frame:09d}"
    root = f"camera_lidar_semantic/{scene}"
    return {tag: f"{root}/{folder}/cam_front_center/{stem.format(folder)}.{suffix}"
            for tag, folder, suffix in (("rgb", "camera", "png"), ("time", "camera", "json"),
                                        ("lidar", "lidar", "npz"), ("labels", "label", "png"))}


def file_for(path, key, checksum, download):
    filename = path / key.rsplit("/", 1)[1]
    if not filename.is_file() and download:
        temporary = filename.with_suffix(filename.suffix + ".part")
        with urlopen(SOURCE_BUCKET + key, timeout=30) as response, temporary.open("wb") as target:
            shutil.copyfileobj(response, target)
        if sha256(temporary.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Unexpected dataset file checksum for {key}")
        temporary.replace(filename)
    data = filename.read_bytes()
    if sha256(data).hexdigest() != checksum:
        raise ValueError(f"Unexpected dataset file checksum for {key}")
    return data


def reference_region(image, color, seed):
    rgb = np.asarray(Image.open(BytesIO(image)).convert("RGB"))
    red, green, blue = bytes.fromhex(color)
    components, _ = connected_labels(np.all(rgb == [red, green, blue], axis=2))
    rows, cols = np.nonzero(components)
    if not len(rows):
        raise ValueError("Reference class is absent from the semantic image")
    pixel_dist = (cols - seed[0]) ** 2 + (rows - seed[1]) ** 2
    closest = int(np.argmin(pixel_dist))
    if pixel_dist[closest] > 28 ** 2:
        raise ValueError("Reference class is too far from the selected target")
    return components == components[rows[closest], cols[closest]]


def load_case(entry, inputs, download):
    source = {tag: file_for(inputs, key, entry["sha256"][tag], download) for tag, key in paths_for(entry).items()}
    info = json.loads(source["time"])
    if info["cam_name"] != CAMERA_ID:
        raise ValueError("Camera metadata does not match the frame channel")
    stamp = info["cam_tstamp"]
    image = Image.open(BytesIO(source["rgb"])).convert("RGB")
    with np.load(BytesIO(source["lidar"]), allow_pickle=False) as data:
        surface = select_measured_surface(data, entry["seed_px"], image.size, stamp)
    reference = reference_region(source["labels"], entry["annotation_color"], entry["seed_px"])
    if reference.shape != (image.height, image.width):
        raise ValueError("Image and reference have different pixel dimensions")
    rows, cols = np.nonzero(reference)
    bounds = [int(cols.min()), int(rows.min()), int(cols.max() + 1), int(rows.max() + 1)]
    key = (entry["scene"], "A2D2_US", entry["frame"], entry["id"], CAMERA_ID, stamp, entry["sha256"]["rgb"])
    returns = surface.get("pixels", [])
    region_agreement = None
    if returns:
        x, y = np.floor(returns).astype(int).T
        region_agreement = float(np.mean(reference[y, x]))
    case = Case(entry["id"], "recorded_a2d2", image, entry["expected_label"], bounds, key, returns)
    return case, {
        "case": case.name, "expected_label": case.label, "camera_stamp_us": stamp,
        "camera_review": entry["camera_review"],
        "reference_supported": region_agreement is not None and region_agreement >= 0.65,
        "reference_region_fraction": region_agreement, "geometry": surface,
    }


def marked_view(case, hint=None):
    image = case.image.copy()
    draw = ImageDraw.Draw(image)
    if case.returns:
        points = np.asarray(case.returns)
        left, top = points.min(axis=0) - 8
        right, bottom = points.max(axis=0) + 8
        draw.rectangle((left, top, right, bottom), outline="#41ffea", width=7)
        for x, y in case.returns:
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill="#41ffea")
    if hint is not None:
        title = f"Possible {hint['label']}" if hint["state"] == "suggested" else "Object type unconfirmed"
        draw.rectangle((15, 15, 405, 72), fill="#162127")
        draw.text((29, 30), title, fill="white", font_size=25)
    image.thumbnail((850, 560), Image.Resampling.LANCZOS)
    return image


def contact_sheet(output, cases, hints=None):
    width, height = 880, 575
    columns = 2
    canvas = Image.new("RGB", (columns * width, ((len(cases) + 1) // columns) * height), "#1a2025")
    draw = ImageDraw.Draw(canvas)
    for i, case in enumerate(cases):
        x, y = (i % columns) * width, (i // columns) * height
        canvas.paste(marked_view(case, hints[i] if hints else None), (x + 15, y + 8))
        draw.text((x + 15, y + 550), f"Case {i + 1}  |  A2D2 recorded camera", fill="white", font_size=20)
    canvas.save(output, quality=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--download", action="store_true", help="Fetch only the listed original A2D2 files")
    parser.add_argument("--model", type=Path, help="Verified Grounding DINO-T snapshot")
    args = parser.parse_args()
    args.inputs.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(parents=True, exist_ok=True)
    entries = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    cases, report = zip(*(load_case(entry, args.inputs, args.download) for entry in entries), strict=True)
    contact_sheet(args.output / "camera-only.jpg", cases)
    if args.model:
        os.environ.update(CUDA_VISIBLE_DEVICES="", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                          TOKENIZERS_PARALLELISM="false")
        import torch

        torch.set_num_threads(4)
        torch.set_num_interop_threads(1)
        hints = []
        for case, row, packet in zip(cases, report, detect_cases(cases, args.model, torch, OUTDOOR_PHRASES), strict=True):
            hint = choose_hint(case.key, packet, case.returns, case.image.size,
                               allowed_labels=set(OUTDOOR_PHRASES.values()))
            stale_packet = {**packet, "key": (*case.key[:5], case.key[5] - 1, case.key[6])}
            assert choose_hint(case.key, stale_packet, case.returns, case.image.size)["state"] == "unavailable"
            row.update(hint=hint, hint_hit=row["reference_supported"] and hit(case, hint), detections=packet["detections"],
                       inference_ms=packet["ms"])
            hints.append(hint)
        contact_sheet(args.output / "camera-with-hints.jpg", cases, hints)
    (args.output / "real-obstruction-review.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
