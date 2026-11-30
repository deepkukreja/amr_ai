#!/usr/bin/env python3
"""Compare optical depth estimators on the fixed THUD++ RGB-D replay detections."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros"))
from replay_rgbd import DEPTH_SCALE, HEIGHT, WEIGHT_SHA, WIDTH, decode, iou, member


SEGMENTATION_SHA = "361fbfabab285c3237700b6bb91d7ecfa602cd945fffda8dbe1242829b71e73f"
PERSON_BGR = (72, 72, 72)
MIN_VALID_MM = 50
MIN_SAMPLES = 20
TOLERANCE_M = 0.25
METHODS = ("centre", "cluster", "mask")


def region(box, shape, inset=0):
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * inset, (y1 - y0) * inset
    h, w = shape
    left, right = np.clip(np.rint([x0 + dx, x1 - dx]).astype(int), 0, w)
    top, bottom = np.clip(np.rint([y0 + dy, y1 - dy]).astype(int), 0, h)
    return np.s_[top:bottom, left:right]


def match_boxes(detections, candidates):
    """Assign each candidate at most once, in descending detection confidence."""
    available = list(range(len(candidates)))
    matches = {}
    for index in sorted(range(len(detections)), key=lambda i: -detections[i]["score"]):
        if not available:
            break
        box = detections[index]["xyxy"]
        winner = max(available, key=lambda j: iou(box, candidates[j]))
        if iou(box, candidates[winner]) >= 0.50:
            matches[index] = winner
            available.remove(winner)
    return matches


def cluster_depth(depth, box):
    """Take the nearest 250 mm interval with support in the inner 60% of the box."""
    crop = depth[region(box, depth.shape, inset=0.20)]
    values = np.sort(crop[crop > MIN_VALID_MM].astype(np.int32))
    needed = max(MIN_SAMPLES, int(np.ceil(0.10 * crop.size)))
    stops = np.searchsorted(values, values + 250, side="right")
    starts = np.flatnonzero(stops - np.arange(values.size) >= needed)
    if starts.size == 0:
        return None
    start = starts[0]
    return float(np.median(values[start:stops[start]]) * DEPTH_SCALE)


def mask_support(depth, mask, *, erode=False):
    if depth.shape != mask.shape:
        raise ValueError("Depth and mask geometry differ")
    if erode:
        mask = cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8),
                         borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    valid = mask & (depth > MIN_VALID_MM)
    if valid.sum() < max(MIN_SAMPLES, 0.10 * int(mask.sum())):
        return None
    return valid


def mask_depth(depth, mask, *, erode=False):
    valid = mask_support(depth, mask, erode=erode)
    return float(np.median(depth[valid]) * DEPTH_SCALE) if valid is not None else None


def scores(cases, method):
    errors = np.array([c[method] - c["reference"] for c in cases if c[method] is not None])
    absolute = np.abs(errors)
    return {
        "estimates": int(errors.size),
        "eligible": len(cases),
        "within25cm": int((absolute <= TOLERANCE_M).sum()),
        "medianAbsoluteCm": round(100 * float(np.median(absolute)), 2) if errors.size else None,
        "p90AbsoluteCm": round(100 * float(np.quantile(absolute, .9)), 2) if errors.size else None,
        "over25cmFar": int((errors > TOLERANCE_M).sum()),
        "over25cmNear": int((errors < -TOLERANCE_M).sum()),
    }


def run(archive, cached, weights):
    import torch
    import ultralytics
    from ultralytics import YOLO
    from amr_detector.depth_geometry import sample_depth

    if hashlib.sha256(weights.read_bytes()).hexdigest() != SEGMENTATION_SHA:
        raise ValueError("Expected the pinned official YOLO26n-seg checkpoint")
    samples = cached["samples"]
    if cached["checkpointSha256"] != WEIGHT_SHA or [f["index"] for f in samples] != list(range(0, 449, 8)):
        raise ValueError("Expected the fixed detector replay inference file")
    torch.set_num_threads(4)
    model = YOLO(weights)
    cases, timings = [], []
    predicted = matched = unsupported_reference = 0
    detector_mask_matches = estimates_on_unmatched = 0
    for frame in samples:
        index, boxes, reference_boxes = frame["index"], frame["boxes"], frame["reference"]
        rgb = member(archive, index, "RGB", "color.png")
        if hashlib.sha256(rgb).hexdigest() != frame["rgbSha"]:
            raise ValueError(f"RGB does not match the fixed detector run at {index}")
        rgb = decode(rgb, cv2.IMREAD_COLOR)
        depth = decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)
        semantic = decode(member(archive, index, "Label/Semantic", "png"), cv2.IMREAD_COLOR)
        if (rgb.shape != (HEIGHT, WIDTH, 3) or semantic.shape != rgb.shape or
                depth.shape != (HEIGHT, WIDTH) or depth.dtype != np.uint16):
            raise ValueError(f"Incompatible capture geometry at {index}")

        started = perf_counter()
        result = model.predict(rgb, imgsz=640, conf=0.25, classes=[0], device="cpu",
                               retina_masks=True, verbose=False)[0]
        timings.append(1000 * (perf_counter() - started))
        segment_boxes = result.boxes.xyxy.cpu().tolist()
        masks = result.masks.data.cpu().numpy().astype(bool) if result.masks is not None else []
        if len(masks) != len(segment_boxes):
            raise ValueError(f"Missing instance masks for segmentation boxes at {index}")
        mask_links = match_boxes(boxes, segment_boxes)
        references = match_boxes(boxes, reference_boxes)
        person_pixels = np.all(semantic == PERSON_BGR, axis=2)
        predicted += len(boxes)
        matched += len(references)
        detector_mask_matches += len(mask_links)
        for j, detection in enumerate(boxes):
            box = detection["xyxy"]
            mask_value = None
            if j in mask_links:
                mask = masks[mask_links[j]]
                if mask.shape != depth.shape:
                    raise ValueError(f"Segmentation mask was not returned in native image coordinates at {index}")
                crop = region(box, depth.shape)
                mask_value = mask_depth(depth[crop], mask[crop], erode=True)
            if j not in references:
                estimates_on_unmatched += int(mask_value is not None)
                continue
            ref_index = references[j]
            ref_box = reference_boxes[ref_index]
            crop = region(ref_box, depth.shape)
            ref = mask_depth(depth[crop], person_pixels[crop], erode=True)
            if ref is None:
                unsupported_reference += 1
                continue
            x0, y0, x1, y1 = box
            cases.append({
                "frame": index, "label": ref_index, "reference": ref,
                "centre": sample_depth(depth, (x0 + x1) / 2, (y0 + y1) / 2),
                "cluster": cluster_depth(depth, box),
                "mask": mask_value,
            })

    common = [c for c in cases if all(c[method] is not None for method in METHODS)]
    return {
        "provenance": {
            "capture": "THUDPP_CAPTURE_2", "sampledFrames": len(samples), "device": "cpu",
            "threads": torch.get_num_threads(), "detectorSha256": WEIGHT_SHA,
            "segmenterSha256": SEGMENTATION_SHA,
            "ultralytics": ultralytics.__version__, "torch": torch.__version__,
        },
        "detections": predicted,
        "matchedLabels": matched,
        "withoutReferenceDepth": unsupported_reference,
        "detectorMaskMatches": detector_mask_matches,
        "maskEstimatesOnUnmatchedDetections": estimates_on_unmatched,
        "maskPredictionMs": {
            "median": round(float(np.median(timings[1:])), 1),
            "p90": round(float(np.quantile(timings[1:], .90)), 1),
        },
        "allReferences": {method: scores(cases, method) for method in METHODS},
        "sharedReferences": {method: scores(common, method) for method in METHODS},
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("inference", type=Path)
    parser.add_argument("segmenter", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        report = run(archive, json.loads(args.inference.read_text(encoding="utf-8")), args.segmenter)
    args.report.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
