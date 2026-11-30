"""Compare LiDAR range with same-run RGB-D observations in the optical frame."""

import argparse
from collections import deque
import json
from pathlib import Path
import time

import numpy as np
import rclpy
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image
from tf2_ros import Buffer, TransformException, TransformListener

from depth_preview import depth_array
from read_nav2 import milliseconds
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
    args, ros_args = parser.parse_known_args()
    if args.samples < 1:
        parser.error("samples must be positive")
    rclpy.init(args=ros_args)
    node = rclpy.create_node("rbw_depth_registration_audit")
    tf = Buffer()
    listener = TransformListener(tf, node)
    images, infos = deque(maxlen=24), deque(maxlen=48)
    node.create_subscription(Image, args.depth_topic, lambda message: images.append(message), qos_profile_sensor_data)
    node.create_subscription(CameraInfo, args.camera_info, lambda message: infos.append(message), qos_profile_sensor_data)
    seen, report, results = set(), [], []
    deadline = time.monotonic() + 50
    next_read = 0
    try:
        while len(report) < args.samples and time.monotonic() < deadline:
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
            try:
                to_optical = tf.lookup_transform(image.header.frame_id, layer["frame"], Time.from_msg(image.header.stamp))
            except TransformException:
                continue
            errors = residuals(cloud["points"], to_optical.transform, image, info)
            if not len(errors):
                continue
            if not report:
                args.report.with_suffix(".snapshot.json").write_text(json.dumps(sample), encoding="utf-8")
            report.append({"stampMs": stamp, "lidarStampMs": cloud["stampMs"], "lidarPoints": len(cloud["points"]),
                           "mapDepthPoints": len(layer["points"]), "comparedPoints": len(errors)})
            results.extend(errors.tolist())
            seen.add(key)
    finally:
        del listener
        node.destroy_node()
        rclpy.try_shutdown()
    if len(report) != args.samples:
        raise RuntimeError(f"Only {len(report)} registered pairs observed within 50 seconds")
    summary = {"pairs": report, "comparedPoints": len(results),
               "maxSkewMs": max(abs(item["lidarStampMs"] - item["stampMs"]) for item in report),
               "medianRangeResidualM": float(np.median(results)), "p90RangeResidualM": float(np.quantile(results, .9))}
    args.report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "pairs"}))


if __name__ == "__main__":
    main()
