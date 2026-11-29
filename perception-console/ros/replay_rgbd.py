#!/usr/bin/env python3
"""Build a local THUD++ Capture 2 replay using inference and the existing ROS fusion node."""

import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import cv2
import numpy as np


CAPTURE = "RGB-D/Real_Scenes/store/dynamic/Capture_2"
WEIGHT_SHA = "646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b"
WIDTH, HEIGHT = 960, 540
PERIOD_MS = 200
DEPTH_SCALE = 0.001
OPTICAL_FRAME = "capture_depth_optical"
VIEW_FRAME = "capture_view_optical"


def member(archive, index, folder, suffix):
    return archive.read(f"{CAPTURE}/{folder}/frame-{index:06d}.{suffix}")


def decode(data, flag):
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), flag)


def write_json(path, value):
    path.write_text(json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")


def infer(archive, weights, output):
    import torch
    import ultralytics
    from ultralytics import YOLO

    digest = hashlib.sha256(weights.read_bytes()).hexdigest()
    if digest != WEIGHT_SHA:
        raise ValueError("Supply the pinned yolo26s.pt checkpoint")
    torch.set_num_threads(4)
    model = YOLO(weights)
    samples = []
    for index in range(0, 449, 8):
        raw = member(archive, index, "RGB", "color.png")
        rgb = decode(raw, cv2.IMREAD_COLOR)
        if rgb.shape != (HEIGHT, WIDTH, 3):
            raise ValueError(f"Unexpected RGB dimensions at {index}")
        result = model.predict(rgb, imgsz=640, conf=0.25, classes=[0], device="cpu", verbose=False)[0]
        boxes = [
            {"xyxy": corners.tolist(), "score": float(score)}
            for corners, score in zip(result.boxes.xyxy.cpu(), result.boxes.conf.cpu())
            if corners[0] < corners[2] and corners[1] < corners[3]
        ]
        labels = json.loads(member(archive, index, "Label/2D_Object_Detection", "color.json"))
        reference = []
        for label in labels["shapes"]:
            if label["label"] == "People":
                (x0, y0), (x1, y1) = label["points"]
                reference.append([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)])
        samples.append({"index": index, "rgbSha": hashlib.sha256(raw).hexdigest(),
                        "boxes": boxes, "reference": reference})
    write_json(output, {"checkpointSha256": digest, "ultralytics": ultralytics.__version__,
                        "torch": torch.__version__, "samples": samples})


def iou(a, b):
    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1])
    return overlap / (area - overlap) if area > overlap else 0.0


def matched_labels(boxes, labels):
    remaining = list(labels)
    for box in sorted(boxes, key=lambda box: box["score"], reverse=True):
        if remaining:
            best = max(range(len(remaining)), key=lambda i: iou(box["xyxy"], remaining[i]))
            if iou(box["xyxy"], remaining[best]) >= 0.5:
                remaining.pop(best)
    return len(labels) - len(remaining)


def point_samples(depth, intrinsics):
    fx, fy, cx, cy = (intrinsics[i] for i in (0, 4, 2, 5))
    v, u = np.mgrid[0:HEIGHT:18, 0:WIDTH:18]
    z = depth[v, u] * DEPTH_SCALE
    xyz = np.stack(((u - cx) * z / fx, (v - cy) * z / fy, z), axis=-1)
    return xyz[z > 0].round(3).tolist()


def fuse(archive, input_path, output):
    import rclpy
    from amr_detector.depth_fusion_3d import DepthFusion3D
    from builtin_interfaces.msg import Time
    from cv_bridge import CvBridge
    from geometry_msgs.msg import TransformStamped
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import CameraInfo, Image
    from tf2_ros import StaticTransformBroadcaster
    from vision_msgs.msg import Detection2D, Detection2DArray, Detection3DArray, ObjectHypothesisWithPose

    names = [name for name in archive.namelist()
             if name.startswith(CAPTURE + "/") and name.endswith("/camera-intrinsics.txt")]
    if len(names) != 1:
        raise ValueError("Expected one calibration for Capture 2")
    k = np.loadtxt(archive.open(names[0])).reshape(3, 3).ravel().tolist()
    if not np.allclose(k, [570, 0, 480, 0, 570, 270, 0, 0, 1]):
        raise ValueError(f"Unexpected Capture 2 intrinsics: {k}")
    report = json.loads(input_path.read_text(encoding="utf-8"))
    samples = report.pop("samples")
    if report["checkpointSha256"] != WEIGHT_SHA or [sample["index"] for sample in samples] != list(range(0, 449, 8)):
        raise ValueError("Unexpected inference checkpoint or frame sequence")

    rclpy.init(args=["--ros-args", "-p", f"rgb_width:={WIDTH}", "-p", f"rgb_height:={HEIGHT}",
                     "-p", f"target_frame:={VIEW_FRAME}", "-p", f"depth_scale:={DEPTH_SCALE}"])
    fusion = DepthFusion3D()
    source = rclpy.create_node("rgbd_replay_capture", use_global_arguments=False)
    executor = SingleThreadedExecutor()
    executor.add_node(fusion)
    executor.add_node(source)
    cv = CvBridge()
    info_pub = source.create_publisher(CameraInfo, "/camera/depth/camera_info", qos_profile_sensor_data)
    depth_pub = source.create_publisher(Image, "/camera/depth/image_raw", qos_profile_sensor_data)
    boxes_pub = source.create_publisher(Detection2DArray, "/amr/detections", 10)
    replies = []
    source.create_subscription(Detection3DArray, "/amr/detections_3d", replies.append, 10)
    tf = StaticTransformBroadcaster(source)

    def wait_for(condition, detail):
        deadline = monotonic() + 4
        while not condition():
            if monotonic() > deadline:
                raise TimeoutError(detail)
            executor.spin_once(timeout_sec=0.05)

    def measure(depth, boxes, tick):
        stamp = Time(sec=1 + tick // 1000, nanosec=(tick % 1000) * 1_000_000)
        image = cv.cv2_to_imgmsg(depth, encoding="16UC1")
        image.header.stamp, image.header.frame_id = stamp, OPTICAL_FRAME
        depth_pub.publish(image)
        wait_for(lambda: fusion.latest_depth_header is not None and fusion.latest_depth_header.stamp == stamp,
                 f"Depth did not arrive at replay tick {tick}")

        array = Detection2DArray()
        array.header = image.header
        for box in boxes:
            det = Detection2D()
            det.header = image.header
            x0, y0, x1, y1 = box["xyxy"]
            det.bbox.center.position.x = (x0 + x1) / 2
            det.bbox.center.position.y = (y0 + y1) / 2
            det.bbox.size_x, det.bbox.size_y = x1 - x0, y1 - y0
            result = ObjectHypothesisWithPose()
            result.hypothesis.class_id, result.hypothesis.score = "person", box["score"]
            det.results.append(result)
            array.detections.append(det)
        boxes_pub.publish(array)
        wait_for(lambda: bool(replies), f"No fused response at replay tick {tick}")
        reply = replies.pop(0)
        if reply.header.stamp != stamp or reply.header.frame_id != VIEW_FRAME:
            raise ValueError(f"Fused result from wrong frame or time at tick {tick}")
        points = []
        for det in reply.detections:
            p = det.results[0].pose.pose.position
            if not (math.isfinite(p.x) and math.isfinite(p.y) and math.isfinite(p.z) and p.z > 0):
                raise ValueError(f"Invalid range at tick {tick}")
            points.append([p.x, p.y, p.z])
        return points

    frames, pixel_errors = [], []
    predicted = labeled = matched = ranged = 0
    fault_index = None
    try:
        wait_for(lambda: all(pub.get_subscription_count() for pub in (info_pub, depth_pub, boxes_pub))
                 and fusion.detection_3d_pub.get_subscription_count(), "ROS topic discovery timed out")
        transform = TransformStamped()
        transform.header.frame_id, transform.child_frame_id = VIEW_FRAME, OPTICAL_FRAME
        transform.transform.rotation.w = 1.0
        tf.sendTransform(transform)
        wait_for(lambda: fusion.tf_buffer.can_transform(VIEW_FRAME, OPTICAL_FRAME, rclpy.time.Time()),
                 "Optical frame transform did not arrive")
        info_pub.publish(CameraInfo(width=WIDTH, height=HEIGHT, k=k))
        wait_for(lambda: fusion.camera_info_received, "CameraInfo did not arrive")
        for sequence, sample in enumerate(samples):
            index, boxes, labels = sample["index"], sample["boxes"], sample["reference"]
            tick = sequence * PERIOD_MS
            raw = member(archive, index, "RGB", "color.png")
            if hashlib.sha256(raw).hexdigest() != sample["rgbSha"]:
                raise ValueError(f"RGB source changed after inference at {index}")
            rgb = decode(raw, cv2.IMREAD_COLOR)
            depth = decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)
            if depth.shape != (HEIGHT, WIDTH) or depth.dtype != np.uint16:
                raise ValueError(f"Expected 960 × 540 uint16 depth at {index}")
            ranges = measure(depth, boxes, tick)
            points = point_samples(depth, k)
            predicted += len(boxes)
            labeled += len(labels)
            matched += matched_labels(boxes, labels)
            ranged += len(ranges)
            for x, y, z in ranges:
                u, v = x / z * k[0] + k[2], y / z * k[4] + k[5]
                error = min(math.hypot((x0 + x1) / 2 - u, (y0 + y1) / 2 - v)
                            for x0, y0, x1, y1 in (box["xyxy"] for box in boxes))
                if error > 1.5:
                    raise ValueError(f"Fused point reprojected {error:.2f} pixels from any box at {index}")
                pixel_errors.append(error)
            if fault_index is None and index > 48 and ranges:
                if measure(np.zeros_like(depth), boxes, tick + 1):
                    raise ValueError("Fusion retained a range on zero depth")
                points, ranges = [], []
                fault_index = index
            image = cv2.resize(rgb, (640, 360), interpolation=cv2.INTER_AREA)
            encoded, jpg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
            if not encoded:
                raise ValueError(f"JPEG encoding failed at {index}")
            frames.append({"index": index, "stampMs": tick, "boxes": boxes, "depth": points or None,
                           "ranges": np.round(ranges, 3).tolist(),
                           "image": "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")})
    finally:
        executor.shutdown()
        source.destroy_node()
        fusion.destroy_node()
        rclpy.shutdown()
    if fault_index is None or not any(frame["index"] > fault_index and frame["ranges"] for frame in frames):
        raise ValueError("Replay requires valid ranges both before and after the depth fault")
    write_json(output, {"source": "THUDPP_CAPTURE_2", "clock": "FRAME_INDEX", "width": WIDTH,
                        "height": HEIGHT, "frames": frames})
    report.update({"frames": len(frames), "predicted": predicted, "labels": labeled,
                   "truePositive": matched, "falsePositive": predicted - matched,
                   "falseNegative": labeled - matched, "ranged": ranged,
                   "maxReprojectionErrorPixels": max(pixel_errors), "zeroDepthFrame": fault_index,
                   "recoveredFrame": next(f["index"] for f in frames if f["index"] > fault_index and f["ranges"])})
    write_json(output.with_suffix(".verification.json"), report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["infer", "fuse"])
    parser.add_argument("archive", type=Path)
    parser.add_argument("source", type=Path, help="Model checkpoint for infer or inference JSON for fuse")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with ZipFile(args.archive) as dataset:
        (infer if args.stage == "infer" else fuse)(dataset, args.source, args.output)
