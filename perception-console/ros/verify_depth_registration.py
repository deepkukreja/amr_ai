"""Compare LiDAR range with same-run RGB-D observations in the optical frame."""

import argparse
from collections import deque
import json
import math
from pathlib import Path
import time

import numpy as np
import rclpy
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image
from tf2_ros import Buffer, TransformException, TransformListener

from depth_preview import depth_array
from moving_depth_metrics import interpolate_truth, map_to_world, wall_offsets
from read_nav2 import milliseconds, yaw_of
from stream_ros import transform_points


def residuals(points, transform, image, calibration):
    optical = transform_points(np.asarray(points), transform)
    optical = optical[np.isfinite(optical).all(axis=1) & (optical[:, 2] > 0.15)]
    if not len(optical):
        return np.empty(0)
    projected = optical @ np.asarray(calibration.k).reshape(3, 3).T
    u, v = np.rint(projected[:, :2] / projected[:, 2:]).astype(int).T
    inside = (u >= 0) & (u < image.width) & (v >= 0) & (v < image.height)
    raw = depth_array(image)
    if raw is None:
        return np.empty(0)
    rgbd_z = raw[v[inside], u[inside]].astype(float)
    if image.encoding == "16UC1":
        rgbd_z *= 0.001
    valid = np.isfinite(rgbd_z) & (rgbd_z > 0) & (rgbd_z <= 30)
    return np.abs(rgbd_z[valid] - optical[inside, 2][valid])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--camera-info", default="/depth_camera/camera_info")
    parser.add_argument("--depth-topic", default="/depth_camera/depth")
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--timeout", type=float, default=50.0)
    parser.add_argument("--moving-wall", type=float, nargs=5, metavar=("X", "Y_MIN", "Y_MAX", "Z_MIN", "Z_MAX"),
                        help="Known Gazebo wall face for a ground-truth-gated moving audit")
    parser.add_argument("--complete-on", type=Path, help="Collect at least the sample count and until this file exists")
    args, ros_args = parser.parse_known_args()
    if args.samples < 1 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("samples and timeout must be positive")
    if args.moving_wall and (not all(map(math.isfinite, args.moving_wall))
                              or not (args.moving_wall[1] < args.moving_wall[2] and args.moving_wall[3] < args.moving_wall[4])):
        parser.error("Invalid wall face bounds")
    rclpy.init(args=ros_args)
    node = rclpy.create_node("rbw_depth_registration_audit")
    tf = Buffer()
    listener = TransformListener(tf, node)
    images, infos = deque(maxlen=24), deque(maxlen=48)
    node.create_subscription(Image, args.depth_topic, lambda message: images.append(message), qos_profile_sensor_data)
    node.create_subscription(CameraInfo, args.camera_info, lambda message: infos.append(message), qos_profile_sensor_data)
    truth = deque(maxlen=320)

    def save_truth(message):
        stamp = Time.from_msg(message.header.stamp).nanoseconds
        p = message.pose.pose.position
        v, w = message.twist.twist.linear, message.twist.twist.angular
        try:
            values = (p.x, p.y, yaw_of(message.pose.pose.orientation), math.hypot(v.x, v.y), abs(w.z))
        except ValueError:
            return
        if all(map(math.isfinite, values)) and (not truth or stamp > truth[-1][0]):
            truth.append((stamp, *values))

    if args.moving_wall:
        from nav_msgs.msg import Odometry
        node.create_subscription(Odometry, "/gazebo/ground_truth/odom", save_truth, qos_profile_sensor_data)
    seen, report, results = set(), [], []
    depth_wall, lidar_wall = [], []
    anchor = None
    deadline = time.monotonic() + args.timeout
    next_read = 0
    try:
        while time.monotonic() < deadline:
            if len(report) >= args.samples and (args.complete_on is None or args.complete_on.is_file()):
                break
            rclpy.spin_once(node, timeout_sec=0.04)
            if time.monotonic() < next_read:
                continue
            next_read = time.monotonic() + 0.12
            try:
                sample = json.loads(args.snapshot.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            layer = sample.get("mapDepth")
            if not layer:
                continue
            cloud, camera, depth = sample["cloud"], sample["camera"], sample["depth"]
            stamp = layer["stampMs"]
            key = (stamp, cloud["stampMs"])
            if key in seen:
                continue
            assert sample["frame"] == layer["frame"] == cloud["frame"]
            assert stamp == camera["stampMs"] == depth["stampMs"]
            assert abs(stamp - cloud["stampMs"]) <= 100 and layer["lidarStampMs"] == cloud["stampMs"]
            image = next((m for m in reversed(images)
                          if m.header.frame_id == layer["sourceFrame"] and milliseconds(m.header.stamp) == stamp), None)
            if image is None:
                continue
            info = next((m for m in reversed(infos) if m.header == image.header), None)
            if info is None:
                continue
            at = Time.from_msg(image.header.stamp)
            world_pose = None
            if args.moving_wall:
                assert sample["mode"] == "SIMULATION" and sample["clock"] == "ROS_SIM"
                world_pose = interpolate_truth(truth, at.nanoseconds)
                if world_pose is None:
                    continue
                if anchor is None:
                    if world_pose[3] >= 0.02 or world_pose[4] >= 0.04:
                        continue
                    try:
                        base = tf.lookup_transform(layer["frame"], "base_footprint", at).transform
                        map_pose = (base.translation.x, base.translation.y, yaw_of(base.rotation))
                    except (TransformException, ValueError):
                        continue
                    anchor = (map_pose, world_pose[:3])
                    args.report.with_suffix(".anchor.json").write_text(
                        json.dumps({"stampMs": stamp, "mapPose": map_pose, "groundTruth": world_pose[:3]}), encoding="utf-8")
                    continue
                if world_pose[3] < 0.05 and world_pose[4] < 0.10:
                    continue
            try:
                to_optical = tf.lookup_transform(image.header.frame_id, layer["frame"], at)
            except TransformException:
                continue
            errors = residuals(cloud["points"], to_optical.transform, image, info)
            if not len(errors):
                continue
            if not report:
                args.report.with_suffix(".snapshot.json").write_text(json.dumps(sample), encoding="utf-8")
            evidence = {"stampMs": stamp, "lidarStampMs": cloud["stampMs"], "lidarPoints": len(cloud["points"]),
                        "mapDepthPoints": len(layer["points"]), "comparedPoints": len(errors)}
            if world_pose is not None:
                evidence.update(groundTruth=list(world_pose[:3]), speedMps=world_pose[3], turnRadps=world_pose[4],
                                medianRangeResidualM=float(np.median(errors)))
                for points, offsets in ((layer["points"], depth_wall), (cloud["points"], lidar_wall)):
                    offsets.extend(wall_offsets(map_to_world(np.asarray(points), *anchor), args.moving_wall))
                args.report.with_suffix(".last-snapshot.json").write_text(json.dumps(sample), encoding="utf-8")
            report.append(evidence)
            results.extend(errors.tolist())
            seen.add(key)
    finally:
        del listener
        node.destroy_node()
        rclpy.try_shutdown()
    if len(report) < args.samples or (args.complete_on is not None and not args.complete_on.is_file()):
        raise RuntimeError(f"Audit ended with {len(report)} registered pairs in {args.timeout:g} wall seconds")
    summary = {"pairs": report, "comparedPoints": len(results),
               "maxSkewMs": max(abs(item["lidarStampMs"] - item["stampMs"]) for item in report),
               "medianRangeResidualM": float(np.median(results)), "p90RangeResidualM": float(np.quantile(results, .9))}
    if args.moving_wall:
        poses = np.asarray([item["groundTruth"] for item in report])
        summary.update(
            minimumMovingSpeedMps=0.05, minimumTurningSpeedRadps=0.10,
            peakSpeedMps=max(item["speedMps"] for item in report), peakTurnRadps=max(item["turnRadps"] for item in report),
            distanceFromAnchorM=float(np.linalg.norm(poses[-1, :2] - anchor[1][:2])),
            headingSpanRad=float(np.ptp(np.unwrap(poses[:, 2]))),
            wall={
                key: {"points": len(values), "medianSignedOffsetM": float(np.median(values)) if values else None,
                      "p90AbsoluteOffsetM": float(np.quantile(np.abs(values), .9)) if values else None}
                for key, values in (("depth", depth_wall), ("lidar", lidar_wall))
            },
        )
    args.report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "pairs"}))


if __name__ == "__main__":
    main()
