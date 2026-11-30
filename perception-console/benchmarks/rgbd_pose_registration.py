#!/usr/bin/env python3
"""Qualify THUD++ Capture 2 optical poses by reprojecting depth across frames."""

import argparse
import json
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np

from foreground_depth import DEPTH_SCALE, HEIGHT, MIN_VALID_MM, PERSON_BGR, WIDTH, decode, member
from replay_rgbd import CAPTURE


def reprojection(source, target, transform, intrinsics):
    """Return sampled, observed and agreeing counts plus median observed error."""
    h, w = source.shape
    v, u = np.mgrid[15:h - 15:12, 15:w - 15:12]
    metres = source[v, u]
    valid = metres > MIN_VALID_MM * DEPTH_SCALE
    pixels = np.column_stack((u[valid], v[valid], np.ones(int(valid.sum()))))
    xyz = (pixels @ np.linalg.inv(intrinsics).T) * metres[valid, None]
    projected = xyz @ transform[:3, :3].T + transform[:3, 3]
    forward = projected[projected[:, 2] > MIN_VALID_MM * DEPTH_SCALE]
    uvz = forward @ intrinsics.T
    x, y = np.rint(uvz[:, :2] / uvz[:, 2:3]).astype(int).T
    inside = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    observed_depth = target[y[inside], x[inside]]
    matchable = observed_depth > MIN_VALID_MM * DEPTH_SCALE
    residuals = np.abs(observed_depth[matchable] - forward[inside][matchable, 2])
    return len(pixels), len(residuals), int((residuals <= 0.10).sum()), (
        float(np.median(residuals)) if residuals.size else None
    )


def read_intrinsics(archive):
    k = np.loadtxt(BytesIO(archive.read(f"{CAPTURE}/Camera_intrinsics/camera-intrinsics.txt")))
    if (k.shape != (3, 3) or not np.all(np.isfinite(k))
            or min(k[0, 0], k[1, 1]) <= 0 or not np.allclose(k[2], [0, 0, 1])):
        raise ValueError("Invalid camera intrinsics")
    return k


def read_pose(archive, index):
    pose = np.loadtxt(BytesIO(member(archive, index, "Label/Pose", "pose.txt")))
    if (pose.shape != (4, 4) or not np.all(np.isfinite(pose))
            or not np.allclose(pose[3], [0, 0, 0, 1])):
        raise ValueError(f"Invalid homogeneous pose at frame {index}")
    rotation = pose[:3, :3]
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-6) or np.linalg.det(rotation) <= 0:
        raise ValueError(f"Invalid rotation at frame {index}")
    return pose


def verify(archive):
    k = read_intrinsics(archive)

    @lru_cache(maxsize=12)
    def read(index):
        depth = decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)
        semantic = decode(member(archive, index, "Label/Semantic", "png"), cv2.IMREAD_COLOR)
        if depth.shape != (HEIGHT, WIDTH) or depth.dtype != np.uint16 or semantic.shape != (HEIGHT, WIDTH, 3):
            raise ValueError(f"Incompatible depth or mask at frame {index}")
        depth[np.all(semantic == PERSON_BGR, axis=2)] = 0
        return depth * DEPTH_SCALE, read_pose(archive, index)

    report = {"capture": "THUDPP_CAPTURE_2", "clock": "FRAME_INDEX", "stride": {}}
    for stride in (1, 8):
        rows = {"worldFromOptical": [], "invertedPose": [], "identity": []}
        for index in range(0, 449 - stride, 8):
            source, p = read(index)
            target, q = read(index + stride)
            transforms = {
                "worldFromOptical": np.linalg.solve(q, p),
                "invertedPose": q @ np.linalg.inv(p),
                "identity": np.eye(4),
            }
            for key, transform in transforms.items():
                rows[key].append(reprojection(source, target, transform, k))

        stats = {}
        for key, values in rows.items():
            sampled, observed, agreeing, medians = zip(*values)
            medians = [error for error in medians if error is not None]
            stats[key] = {
                "pairs": len(values),
                "sourceSamples": sum(sampled),
                "observed": sum(observed),
                "within10cm": sum(agreeing),
                "medianPairErrorCm": round(100 * float(np.median(medians)), 2) if medians else None,
            }
        report["stride"][str(stride)] = stats
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        report = verify(archive)
    content = json.dumps(report, indent=2, allow_nan=False)
    args.report.write_text(content + "\n", encoding="utf-8")
    print(content)
