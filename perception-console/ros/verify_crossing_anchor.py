"""Score measured target points against the independently recorded Gazebo jacket."""

import argparse
from bisect import bisect_left
import json
import math
from pathlib import Path

import numpy as np

from export_slam_replay import messages, time_ns
from moving_depth_metrics import interpolate_truth, map_to_world
from read_nav2 import yaw_of


def jacket_surface_distance(point, target):
    offset = np.abs(point - (target + [0, 0, 1.19])) - [0.16, 0.22, 0.30]
    return float(np.linalg.norm(np.maximum(offset, 0))) if max(offset) > 0 else float(-max(offset))


def verify(bag, capture, target_trace):
    if capture.get("crossingMask") != "GAZEBO_JACKET" or not target_trace:
        raise ValueError("Expected a Gazebo jacket capture and its recorded model poses")
    robot = []
    for _, message in messages(bag, ["/gazebo/ground_truth/odom"]):
        p, q = message.pose.pose.position, message.pose.pose.orientation
        v, w = message.twist.twist.linear, message.twist.twist.angular
        robot.append((time_ns(message), p.x, p.y, yaw_of(q), math.hypot(v.x, v.y), abs(w.z)))
    robot.sort()
    times = [row[0] for row in target_trace]
    origin = None
    scored = []
    for frame in capture["frames"]:
        stamp = frame["stampMs"] * 1_000_000
        pose = frame.get("pose")
        actual = interpolate_truth(robot, stamp)
        if origin is None and pose and actual and actual[3] < 0.02 and actual[4] < 0.04:
            origin = ([pose["x"], pose["y"], pose["yaw"]], actual[:3])
        mask = frame.get("crossing")
        anchor = mask.get("anchor") if mask else None
        if origin is None or not anchor or not actual:
            continue
        index = bisect_left(times, stamp)
        nearby = min(target_trace[max(0, index - 1):index + 1], key=lambda row: abs(row[0] - stamp))
        if abs(nearby[0] - stamp) > 30_000_000:
            continue
        assert anchor["stampMs"] == mask["stampMs"] == frame["camera"]["stampMs"] == frame["depth"]["stampMs"]
        assert anchor["frame"] == frame["frame"] and anchor["sourceFrame"] == frame["depth"]["frame"]
        point = map_to_world(np.asarray([anchor["position"]]), *origin)[0]
        error = jacket_surface_distance(point, np.asarray(nearby[1:]))
        scored.append({"surfaceErrorM": error, "speedMps": actual[3], "targetY": nearby[2], "position": actual[:2]})
    moving = [item for item in scored if item["speedMps"] >= 0.05]
    errors = [item["surfaceErrorM"] for item in scored]
    if len(scored) < 12 or len(moving) < 5 or np.quantile(errors, .95) > 0.12:
        raise ValueError("Insufficient moving evidence or excessive jacket surface error")
    return {
        "frames": len(capture["frames"]), "scoredAnchors": len(scored), "anchorsWhileMoving": len(moving),
        "medianSurfaceErrorM": float(np.median(errors)), "p95SurfaceErrorM": float(np.quantile(errors, .95)),
        "robotDisplacementM": math.dist(scored[0]["position"], scored[-1]["position"]),
        "targetLateralTravelM": max(item["targetY"] for item in scored) - min(item["targetY"] for item in scored),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("target_truth", type=Path)
    args = parser.parse_args()
    capture = json.loads(args.capture.read_text(encoding="utf-8"))
    target = json.loads(args.target_truth.read_text(encoding="utf-8"))
    print(json.dumps(verify(args.bag, capture, target), indent=2))
