"""Replay a measured optical anchor against its matching RGB-D sample."""

import argparse
import json
import os
from math import ceil, floor
from pathlib import Path
from zipfile import ZipFile

import numpy as np

MIN_DEPTH_M = 0.05
DEPTH_AGREEMENT_M = 0.15
HALF_WIDTH_M = 0.55
HALF_HEIGHT_M = 0.70
CAPTION_PROMPT = "Can you describe this image?"

# Select seeds before inference. Normalized coordinates select nearby measured
# cloud points. They are not object bounds or inputs to the model.
STORE_EVENTS = (
    (40, 0.887, 0.556, "person"),
    (62, 0.581, 0.614, "person"),
    (100, 0.457, 0.572, "shelving with products"),
    (157, 0.540, 0.609, "person"),
    (231, 0.439, 0.702, "stacked boxes"),
    (275, 0.452, 0.648, "person"),
    (350, 0.806, 0.852, "produce display"),
    (375, 0.069, 0.603, "person"),
)


def project_crop(depth_mm, intrinsics, anchor_m, rgb_key, depth_key, anchor_key):
    """Return a crop only for a same-sample point corroborated by depth."""
    if rgb_key != depth_key or rgb_key != anchor_key:
        return {"status": "sample_mismatch"}
    if intrinsics is None:
        return {"status": "uncalibrated"}
    if depth_mm is None:
        return {"status": "missing_depth"}
    k = np.asarray(intrinsics)
    if (k.shape != (3, 3) or not np.isfinite(k).all() or min(k[0, 0], k[1, 1]) <= 0
            or not np.allclose(k[2], [0, 0, 1])):
        return {"status": "uncalibrated"}
    anchor = np.asarray(anchor_m, dtype=float)
    if anchor.shape != (3,) or not np.isfinite(anchor).all() or anchor[2] <= MIN_DEPTH_M:
        return {"status": "invalid_projection"}
    width, height = depth_mm.shape[1], depth_mm.shape[0]
    z = anchor[2]
    u, v = (k @ anchor)[:2] / z
    if not (0 <= u < width and 0 <= v < height):
        return {"status": "invalid_projection"}
    x = min(round(u), width - 1)
    y = min(round(v), height - 1)
    patch_m = depth_mm[max(0, y - 4):y + 5, max(0, x - 4):x + 5] * 0.001
    valid = patch_m[np.isfinite(patch_m) & (patch_m > MIN_DEPTH_M)]
    if valid.size < 20:
        return {"status": "missing_depth"}
    residual = abs(float(np.median(valid) - z))
    if residual > DEPTH_AGREEMENT_M:
        return {"status": "depth_disagreement"}
    dx = HALF_WIDTH_M * k[0, 0] / z
    dy = HALF_HEIGHT_M * k[1, 1] / z
    bounds = [max(0, floor(u - dx)), max(0, floor(v - dy)),
              min(width, ceil(u + dx)), min(height, ceil(v + dy))]
    return {
        "status": "matched",
        "anchor_px": [x, y],
        "bounds": bounds,
        "support_pixels": int(valid.size),
        "depth_residual_m": round(residual, 4),
    }


def nearest_anchor(points, intrinsics, pixel):
    if points is None or len(points) == 0:
        return None
    xyz = np.asarray(points, dtype=float)
    pixels = (xyz @ intrinsics.T)[:, :2] / xyz[:, 2:3]
    distance = np.linalg.norm(pixels - pixel, axis=1)
    closest = int(np.argmin(distance))
    if distance[closest] > 25:
        return None
    return xyz[closest]


def read_store_cases(archive, recording):
    import cv2
    from PIL import Image
    from rgbd_pose_registration import read_intrinsics
    from replay_rgbd import CAPTURE, decode, member

    frames = {frame["index"]: frame for frame in recording["frames"]}
    k = read_intrinsics(archive)
    for index, u, v, reference in STORE_EVENTS:
        frame = frames[index]
        rgb = decode(member(archive, index, "RGB", "color.png"), cv2.IMREAD_COLOR)
        depth = decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)
        if rgb.shape[:2] != depth.shape or depth.dtype != np.uint16:
            raise ValueError(f"Incompatible RGB and depth for frame {index}")
        key = (CAPTURE, "front_optical", index)
        pixel = np.array([u * depth.shape[1], v * depth.shape[0]])
        anchor = nearest_anchor(frame["depth"], k, pixel)
        evidence = {"sample": index, "reference": reference, "status": "no_nearby_anchor"}
        if anchor is not None:
            evidence.update(anchor_m=anchor.tolist(), **project_crop(depth, k, anchor, key, key, key))
        image = Image.fromarray(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB))
        crop = image.crop(evidence["bounds"]) if evidence["status"] == "matched" else None
        yield evidence, image, crop


def evaluate_captions(cases, model):
    os.environ.update({
        "CUDA_VISIBLE_DEVICES": "",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "TOKENIZERS_PARALLELISM": "false",
    })
    import torch
    from PIL import Image
    from benchmark_obstacle_advice import IMAGE_EDGE, load_vlm, timed

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    infer = load_vlm(model, caption_prompt=CAPTION_PROMPT)
    timed(infer, Image.new("RGB", (640, 480)), "caption")
    for case, full, crop in cases:
        # Keep the two inputs separate. The model sees neither the reference label
        # nor the anchor or other sample metadata.
        captions = {}
        for variant, image in (("full", full), ("crop", crop)):
            if image is not None:
                image.thumbnail((IMAGE_EDGE, IMAGE_EDGE), Image.Resampling.LANCZOS)
                captions[variant] = timed(infer, image, "caption")
        result = {"sample": case["sample"], **captions}
        print(json.dumps(result), flush=True)
        yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="THUD++ RGB-D ZIP")
    parser.add_argument("replay", type=Path, help="Dense THUD++ world replay JSON")
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", type=Path, help="Local SmolVLM snapshot for the paired caption run")
    args = parser.parse_args()
    recording = json.loads(args.replay.read_text(encoding="utf-8"))
    if recording["source"] != "THUDPP_CAPTURE_2" or recording["clock"] != "FRAME_INDEX":
        parser.error("Expected the THUD++ Capture 2 frame-index replay")
    args.output.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.archive) as archive:
        cases = list(read_store_cases(archive, recording))
    for case, image, crop in cases:
        prefix = str(case["sample"])
        image.save(args.output / f"{prefix}-full.png")
        crop_path = args.output / f"{prefix}-crop.png"
        if crop is not None:
            crop.save(crop_path)
        else:
            crop_path.unlink(missing_ok=True)
    (args.output / "geometry.json").write_text(
        json.dumps([case for case, _, _ in cases], indent=2) + "\n", encoding="utf-8"
    )
    if args.model is not None:
        captions = {"prompt": CAPTION_PROMPT, "results": list(evaluate_captions(cases, args.model))}
        (args.output / "captions.json").write_text(
            json.dumps(captions, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
