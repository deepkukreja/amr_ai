#!/usr/bin/env python3
"""Build the dense, read-only THUD++ dataset-world replay on CPU."""

import argparse
import base64
import hashlib
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np

from foreground_depth import SEGMENTATION_SHA, decode, mask_support, match_boxes, member, region
from rgbd_pose_registration import read_intrinsics, read_pose
from replay_rgbd import DEPTH_SCALE, HEIGHT, WEIGHT_SHA, WIDTH, write_json

PERIOD_MS = 67
FRAME_COUNT = 449


def mask_anchor(depth, mask, box, intrinsics):
    """Return a measured optical point near the supported mask's median depth."""
    crop = region(box, depth.shape)
    valid = mask_support(depth[crop], mask[crop], erode=True)
    if valid is None:
        return None
    v, u = np.nonzero(valid)
    samples = depth[crop][v, u]
    pixel_distance = (v - np.median(v)) ** 2 + (u - np.median(u)) ** 2
    chosen = np.lexsort((pixel_distance, np.abs(samples - np.median(samples))))[0]
    ray = np.array([u[chosen] + crop[1].start, v[chosen] + crop[0].start, 1])
    return np.linalg.solve(intrinsics, ray) * (float(samples[chosen]) * DEPTH_SCALE)


def cloud_samples(depth, intrinsics):
    v, u = np.mgrid[0:HEIGHT:32, 0:WIDTH:32]
    z = depth[v, u].ravel() * DEPTH_SCALE
    valid = z > 0.05
    rays = np.column_stack((u.ravel()[valid], v.ravel()[valid], np.ones(valid.sum())))
    points = np.linalg.solve(intrinsics, rays.T).T * z[valid, None]
    return points.round(3).tolist()


def encode_preview(rgb):
    image = cv2.resize(rgb, (640, 360), interpolation=cv2.INTER_AREA)
    encoded, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 76])
    if not encoded:
        raise ValueError("Could not encode preview frame")
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


def record(archive, detector_path, segmenter_path, inject):
    from ultralytics import YOLO

    for path, digest in ((detector_path, WEIGHT_SHA), (segmenter_path, SEGMENTATION_SHA)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected checkpoint checksum for {path.name}")
    intrinsics = read_intrinsics(archive)
    detector, segmenter = YOLO(detector_path), YOLO(segmenter_path)
    options = dict(imgsz=640, conf=0.25, classes=[0], device="cpu", verbose=False)
    frames = []
    for index in range(FRAME_COUNT):
        rgb = decode(member(archive, index, "RGB", "color.png"), cv2.IMREAD_COLOR)
        depth = decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)
        pose = read_pose(archive, index)
        if rgb.shape != (HEIGHT, WIDTH, 3) or depth.shape != (HEIGHT, WIDTH) or depth.dtype != np.uint16:
            raise ValueError(f"Incompatible capture geometry at frame {index}")
        detection = detector.predict(rgb, **options)[0]
        boxes = [
            {"xyxy": corners.tolist(), "score": float(score)}
            for corners, score in zip(detection.boxes.xyxy.cpu(), detection.boxes.conf.cpu())
            if corners[0] < corners[2] and corners[1] < corners[3]
        ]
        ranges = []
        if boxes:
            result = segmenter.predict(rgb, retina_masks=True, **options)[0]
            if result.masks is not None:
                masks = result.masks.data.cpu().numpy().astype(bool)
                for box_index, mask_index in match_boxes(boxes, result.boxes.xyxy.cpu().tolist()).items():
                    anchor = mask_anchor(depth, masks[mask_index], boxes[box_index]["xyxy"], intrinsics)
                    if anchor is not None:
                        ranges.append(anchor.round(3).tolist())
        frame = {
            "index": index, "stampMs": index * PERIOD_MS, "image": encode_preview(rgb),
            "boxes": boxes, "depth": cloud_samples(depth, intrinsics) or None,
            "ranges": ranges, "pose": {"index": index, "matrix": pose[:3].ravel().round(8).tolist()},
        }
        if inject and index in (56, 216):
            if not ranges or not frame["depth"]:
                raise ValueError(f"Dropout check requires recorded depth and a mask anchor at {index}")
            if index == 56:
                frame.update(fault="DEPTH", depth=None, ranges=[])
            else:
                frame.update(fault="POSE", pose=None)
        frames.append(frame)
        if index % 64 == 63:
            print(f"Processed {index + 1}/{FRAME_COUNT} source frames", flush=True)
    return frames


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("detector", type=Path)
    parser.add_argument("segmenter", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inject-dropouts", action="store_true")
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        frames = record(archive, args.detector, args.segmenter, args.inject_dropouts)
    write_json(args.output, {
        "source": "THUDPP_CAPTURE_2", "clock": "FRAME_INDEX", "space": "DATASET_WORLD",
        "width": WIDTH, "height": HEIGHT, "frames": frames,
    })
    print(f"Saved {len(frames)} frames, {sum(bool(f['ranges']) and bool(f['pose']) for f in frames)} with world markers")
