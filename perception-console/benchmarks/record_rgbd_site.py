#!/usr/bin/env python3
"""Add repeatedly observed, RGB-colored site points to the THUD++ world replay."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np

from rgbd_pose_registration import read_intrinsics, read_pose
from replay_rgbd import DEPTH_SCALE, HEIGHT, WIDTH, decode, member, write_json


VOXEL_M = 0.08
MAX_POINTS = 24_000
KEYFRAME_STEP = 4
PIXEL_STEP = 12
MIN_FRAME_SUPPORT = 3
MIN_SPAN_MS = 500
BOX_PADDING_PX = 8


def background_pixels(u, v, boxes):
    background = np.ones(u.shape, dtype=bool)
    for box in boxes:
        left, top, right, bottom = box["xyxy"]
        pad = BOX_PADDING_PX
        background &= ~((u >= left - pad) & (u < right + pad) & (v >= top - pad) & (v < bottom + pad))
    return background


def repeated_samples(points, colors, stamps):
    """Keep one original RGB and depth sample per persistently measured voxel."""
    if not len(points):
        return []
    keys = np.floor(points / VOXEL_M).astype(np.int32)
    _, first_per_frame = np.unique(np.column_stack((keys, stamps)), axis=0, return_index=True)
    points, colors, stamps, keys = (values[first_per_frame] for values in (points, colors, stamps, keys))
    starts = np.flatnonzero(np.r_[True, np.any(keys[1:] != keys[:-1], axis=1)])
    counts = np.diff(np.r_[starts, len(keys)])
    lasts = starts + counts - 1
    keep = (counts >= MIN_FRAME_SUPPORT) & (stamps[lasts] - stamps[starts] >= MIN_SPAN_MS)
    centres = np.add.reduceat(points, starts, axis=0) / counts[:, None]
    groups = np.repeat(np.arange(len(starts)), counts)
    distance = np.sum((points - centres[groups]) ** 2, axis=1)
    representatives = np.lexsort((distance, groups))[starts[keep]]
    if len(representatives) > MAX_POINTS:
        representatives = representatives[np.linspace(0, len(representatives) - 1, MAX_POINTS, dtype=int)]
    return [[*xyz, *rgb] for xyz, rgb in zip(points[representatives].round(4).tolist(), colors[representatives].tolist())]


def record_site(archive, recording):
    if (recording.get("source") != "THUDPP_CAPTURE_2" or recording.get("space") != "DATASET_WORLD"
            or recording.get("clock") != "FRAME_INDEX" or (recording.get("width"), recording.get("height")) != (WIDTH, HEIGHT)):
        raise ValueError("Use the THUD++ Store Capture 2 dataset-world replay")
    v, u = np.mgrid[:HEIGHT:PIXEL_STEP, :WIDTH:PIXEL_STEP].reshape(2, -1)
    rays = np.linalg.solve(read_intrinsics(archive), np.stack((u, v, np.ones_like(u)))).T
    xyz, rgb, stamps = [], [], []
    for frame in recording["frames"][::KEYFRAME_STEP]:
        if frame["pose"] is None or frame["depth"] is None:
            continue
        index = frame["index"]
        pose = np.asarray(frame["pose"]["matrix"]).reshape(3, 4)
        if frame["pose"]["index"] != index or not np.allclose(read_pose(archive, index)[:3], pose, atol=1e-7):
            raise ValueError(f"Capture and replay poses differ at frame {index}")
        color = decode(member(archive, index, "RGB", "color.png"), cv2.IMREAD_COLOR)
        depth = decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)
        if color.shape != (HEIGHT, WIDTH, 3) or depth.shape != (HEIGHT, WIDTH) or depth.dtype != np.uint16:
            raise ValueError(f"Incompatible capture geometry at frame {index}")
        z = depth[v, u] * DEPTH_SCALE
        keep = (z >= 0.20) & (z <= 12) & background_pixels(u, v, frame["boxes"])
        if keep.any():
            xyz.append((rays[keep] * z[keep, None]) @ pose[:, :3].T + pose[:, 3])
            rgb.append(color[v[keep], u[keep], ::-1])
            stamps.append(np.full(int(keep.sum()), frame["stampMs"], dtype=np.int32))
    if len(xyz) < MIN_FRAME_SUPPORT:
        raise ValueError("Too few usable RGB-D viewpoints")
    points = repeated_samples(np.concatenate(xyz), np.concatenate(rgb), np.concatenate(stamps))
    if not points:
        raise ValueError("No persistent site points found")
    return {"method": "REPEATED_RGBD", "voxelM": VOXEL_M, "sampledFrames": len(xyz), "points": points}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.replay.resolve() == args.output.resolve():
        parser.error("Choose a separate output path")
    recording = json.loads(args.replay.read_text(encoding="utf-8"))
    with ZipFile(args.archive) as archive:
        site = record_site(archive, recording)
    write_json(args.output, {**recording, "siteContext": site})
    print(f"Saved {len(site['points'])} recorded site points from {site['sampledFrames']} keyframes")
