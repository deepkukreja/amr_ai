#!/usr/bin/env python3
"""Check the scene replay against independent model- and sensor-source evidence."""
import argparse
import base64
from bisect import bisect_left
import json
from pathlib import Path

import cv2
import numpy as np


def metrics(values):
    return {"count": len(values), "median": round(float(np.median(values)), 3),
            "p95": round(float(np.percentile(values, 95)), 3), "max": round(float(max(values)), 3)}


def verify(output):
    frames = json.loads(output.joinpath("replay.json").read_text(encoding="utf-8"))["frames"]
    fixture = json.loads(output.joinpath("fixture-truth.json").read_text(encoding="utf-8"))
    truth = fixture["poses"]
    times = [pose["stampMs"] for pose in truth]
    fx, _, cx, _, fy, cy, *_ = fixture["cameraK"]

    def nearest(stamp):
        index = bisect_left(times, stamp)
        return min(truth[max(0, index - 1):index + 1], key=lambda pose: abs(pose["stampMs"] - stamp))

    skew = []
    pose_errors = []
    pixel_errors = []
    visible_cloud_frames = []
    missing = []
    calibrated = 0
    for frame in frames:
        stamp = frame["stampMs"]
        elapsed = (stamp - fixture["startStampMs"]) / 1000
        camera = frame["camera"]
        cloud = np.asarray(frame["cloud"]["points"])
        pose = frame["pose"]
        measured = nearest(stamp)
        pose_errors.append(np.linalg.norm(np.array([pose["x"], pose["y"]]) - measured["rig"]))
        assert len(cloud) and frame["cloud"]["stampMs"] == stamp == pose["stampMs"]
        if camera is None:
            missing.append(elapsed)
            continue
        skew.append(stamp - camera["stampMs"])
        calibrated += int(camera["overlay"] == "registered" and bool(camera["segments"]))
        if not 11 <= elapsed <= 15:
            continue
        at_camera = nearest(camera["stampMs"])
        robot_x, robot_y = at_camera["rig"]
        actor_x, actor_y = at_camera["crossing"]
        observed = cloud[(abs(cloud[:, 0] - actor_x) <= 0.19) & (abs(cloud[:, 1] - actor_y) <= 0.24)
                         & (cloud[:, 2] >= 0.78) & (cloud[:, 2] <= 1.5)]
        if len(observed) >= 2:
            visible_cloud_frames.append({"stampMs": stamp, "points": len(observed)})
        front_depth = actor_x - 0.16 - robot_x - 0.25
        u = cx - fx * (actor_y - robot_y) / front_depth
        # Compare the visible near face of the jacket, clipped to the image region sampled below.
        top = max(0, cy - fy * (1.49 - 0.92) / front_depth)
        bottom = min(cy, cy - fy * (0.89 - 0.92) / front_depth)
        if not 80 < u < camera["width"] - 80 or bottom - top < 50:
            continue
        v = (top + bottom) / 2
        image = cv2.imdecode(np.frombuffer(base64.b64decode(camera["jpeg"]), dtype=np.uint8), cv2.IMREAD_COLOR)
        b, g, r = cv2.split(image.astype(float))
        mask = (r > 1.35 * g) & (g > 1.35 * b) & (r > 100)
        mask[int(cy):] = False
        ys, xs = np.nonzero(mask)
        if len(xs) > 300:
            pixel_errors.append(float(np.hypot(np.median(xs) - u, np.median(ys) - v)))

    assert len(frames) >= 80 and frames[0]["pose"]["x"] < -4 and frames[-1]["pose"]["x"] > 4
    assert 4 <= len(missing) <= 8 and min(missing) >= 18 and max(missing) < 19.2
    assert max(skew) <= 100 and max(pose_errors) < 0.06
    assert calibrated >= 0.9 * len(skew)
    assert len(pixel_errors) >= 3 and np.median(pixel_errors) < 15
    assert len(visible_cloud_frames) >= 6
    return {
        "frames": len(frames), "durationMs": frames[-1]["stampMs"] - frames[0]["stampMs"],
        "rigX": [frames[0]["pose"]["x"], frames[-1]["pose"]["x"]],
        "cameraLidarSkewMs": metrics(skew), "rigPoseAgainstNearestModelSampleM": metrics(pose_errors),
        "torsoProjectionErrorPx": metrics(pixel_errors), "registeredOverlays": calibrated,
        "missingCameraFrames": len(missing), "crossingCloudFrames": len(visible_cloud_frames),
        "crossingCloudExample": max(visible_cloud_frames, key=lambda frame: frame["points"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    report = verify(args.capture)
    args.capture.joinpath("verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
