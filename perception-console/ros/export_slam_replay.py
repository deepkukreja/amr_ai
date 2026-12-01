"""Export a browser replay from a saved Gazebo SLAM MCAP without starting ROS nodes."""

import argparse
from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path

import numpy as np
import rosbag2_py
from rclpy.duration import Duration
from rclpy.serialization import deserialize_message
from rclpy.time import Time
from rosidl_runtime_py.utilities import get_message
from tf2_ros import Buffer, TransformException

from crossing_anchor import anchor_from_mask, jacket_mask, registered_pixels
from depth_preview import depth_preview
from depth_registration import MAX_LIDAR_SKEW_MS, optical_points
from read_nav2 import yaw_of
from stream_ros import camera_pixels, camera_preview, compact_map, registered_cloud, transform_points


NS_PER_MS = 1_000_000
MAX_FRAMES = 180
MAX_ODOM_GAP_NS = 150 * NS_PER_MS


def time_ns(message):
    stamp = message.header.stamp
    return stamp.sec * 1_000_000_000 + stamp.nanosec


def messages(bag, topics):
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag), storage_id="mcap"),
                rosbag2_py.ConverterOptions("cdr", "cdr"))
    classes = {item.name: get_message(item.type)
               for item in reader.get_all_topics_and_types() if item.name in topics}
    missing = set(topics) - classes.keys()
    if missing:
        raise ValueError(f"Missing capture topics: {', '.join(sorted(missing))}")
    reader.set_filter(rosbag2_py.StorageFilter(topics=list(topics)))
    while reader.has_next():
        topic, data, _ = reader.read_next()
        yield topic, deserialize_message(data, classes[topic])


def bounded_odometry(stamps, at):
    index = bisect_left(stamps, at)
    if index < len(stamps) and stamps[index] == at:
        return True
    return 0 < index < len(stamps) and stamps[index] - stamps[index - 1] <= MAX_ODOM_GAP_NS


def lookup(buffer, odometry, target, source, at):
    if not bounded_odometry(odometry, at):
        return None
    try:
        return buffer.lookup_transform(target, source, Time(nanoseconds=at)).transform
    except TransformException:
        return None


def read_geometry(args, start, end):
    buffer = Buffer(cache_time=Duration(seconds=120))
    maps, calibrations, rgb_infos, odometry = {}, {}, {}, set()
    preceding_map = None
    padding = 5_000 * NS_PER_MS
    topics = [args.map_topic, args.tf_topic, "/tf_static", args.info_topic]
    for topic, message in messages(args.bag, topics):
        if topic in (args.tf_topic, "/tf_static"):
            for link in message.transforms:
                at = time_ns(link)
                if topic == "/tf_static":
                    buffer.set_transform_static(link, "recorded")
                elif start - padding <= at <= end + padding:
                    buffer.set_transform(link, "recorded")
                    if link.header.frame_id == args.odom_frame and link.child_frame_id == args.base_frame:
                        odometry.add(at)
        elif topic == args.map_topic and message.header.frame_id == args.map_frame:
            at = time_ns(message)
            if at < start and (preceding_map is None or at > preceding_map[0]):
                preceding_map = (at, message)
            elif start <= at <= end:
                maps[at] = message
        elif topic == args.info_topic:
            at = time_ns(message)
            if start <= at <= end:
                if message.header.frame_id == args.depth_frame:
                    calibrations[at] = message
                if args.crossing_mask:
                    rgb_infos[at, message.header.frame_id] = message
    if preceding_map is not None:
        maps[preceding_map[0]] = preceding_map[1]
    grids = {}
    for at, message in maps.items():
        grid = compact_map(message)
        if grid is not None:
            grids[at] = grid
    return buffer, sorted(odometry), grids, calibrations, rgb_infos


def select_frames(calibrations, map_stamps, period_ns):
    if not map_stamps:
        raise ValueError("No usable occupancy grid in the recording window")
    chosen = []
    for at in sorted(calibrations):
        if at >= map_stamps[0] and (not chosen or at - chosen[-1] >= period_ns):
            chosen.append(at)
    if not 2 <= len(chosen) <= MAX_FRAMES:
        raise ValueError(f"Choose a window and step that yield 2–{MAX_FRAMES} samples")
    return chosen


def read_sensors(args, chosen, buffer, odometry):
    selected = set(chosen)
    camera, depth, clouds, masks = {}, {}, {}, {}
    topics = [args.rgb_topic, args.depth_topic, args.lidar_topic]
    for topic, message in messages(args.bag, topics):
        at = time_ns(message)
        if topic == args.lidar_topic:
            start = bisect_left(chosen, at)
            end = bisect_right(chosen, at + MAX_LIDAR_SKEW_MS * NS_PER_MS)
            if start == end:
                continue
            transform = lookup(buffer, odometry, args.map_frame, message.header.frame_id, at)
            cloud = registered_cloud(message, transform, args.map_frame) if transform else None
            if cloud and cloud["points"]:
                for sample in chosen[start:end]:
                    if sample not in clouds or at > clouds[sample][0]:
                        clouds[sample] = (at, cloud)
        elif at in selected:
            if topic == args.rgb_topic:
                pixels = camera_pixels(message)
                if pixels is not None:
                    camera[at] = camera_preview(message, pixels)
                    if args.crossing_mask and pixels.ndim == 3 and pixels.shape[2] == 3:
                        mask = jacket_mask(pixels[..., ::-1])
                        if mask is not None:
                            masks[at] = mask
            elif message.header.frame_id == args.depth_frame:
                depth[at] = message
    return camera, depth, {sample: cloud for sample, (_, cloud) in clouds.items()}, masks


def build_capture(args):
    start = args.start_ms * NS_PER_MS
    end = args.end_ms * NS_PER_MS
    buffer, odometry, grids, calibrations, rgb_infos = read_geometry(args, start, end)
    map_stamps = sorted(grids)
    chosen = select_frames(calibrations, map_stamps, args.step_ms * NS_PER_MS)
    camera, depth, clouds, masks = read_sensors(args, chosen, buffer, odometry)
    frames = []
    for sequence, at in enumerate(chosen, start=1):
        stamp = at // NS_PER_MS
        rgb = camera.get(at)
        image = depth.get(at)
        cloud = clouds.get(at)
        optical_preview = depth_preview(image) if image is not None else None
        raw_depth = {**optical_preview, "frame": args.depth_frame, "stampMs": stamp} if optical_preview else None
        pose = None
        base = lookup(buffer, odometry, args.map_frame, args.base_frame, at)
        if base and all(map(math.isfinite, (base.translation.x, base.translation.y))):
            pose = {"x": base.translation.x, "y": base.translation.y, "yaw": yaw_of(base.rotation), "stampMs": stamp}
        projected = None
        extrinsic = lookup(buffer, odometry, args.map_frame, args.depth_frame, at) if raw_depth else None
        if cloud and rgb and raw_depth:
            points = optical_points(image, calibrations[at]) if extrinsic else None
            if points is not None:
                xyz = transform_points(points, extrinsic)
                if np.isfinite(xyz).all():
                    projected = {"frame": args.map_frame, "sourceFrame": args.depth_frame, "stampMs": stamp,
                                 "lidarStampMs": cloud["stampMs"], "points": xyz.round(3).tolist()}
        frames.append({
            "version": 1, "session": args.bag.resolve().name, "sequence": sequence, "stampMs": stamp,
            "frame": args.map_frame, "mode": "SIMULATION", "source": "ROS_MONITOR", "clock": "ROS_SIM",
            "site": args.site, "occupancy": grids[map_stamps[bisect_right(map_stamps, at) - 1]],
            "pose": pose, "camera": rgb, "depth": raw_depth, "cloud": cloud, "mapDepth": projected,
        })
        if args.crossing_mask:
            mask = masks.get(at)
            crossing = None
            if mask is not None and rgb is not None:
                aligned = pose and registered_pixels(
                    buffer, at, rgb_infos.get((at, rgb["frame"])), calibrations[at], mask.shape)
                crossing = anchor_from_mask(mask, image, calibrations[at], extrinsic if aligned else None,
                                            args.map_frame, stamp)
            frames[-1]["crossing"] = crossing
    if sum(frame["mapDepth"] is not None for frame in frames) < 2:
        raise ValueError("The capture has fewer than two aligned LiDAR and RGB-D samples")
    return {"version": 1, "frames": frames, **({"crossingMask": "GAZEBO_JACKET"} if args.crossing_mask else {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start-ms", type=int, required=True, help="First ROS acquisition time to include")
    parser.add_argument("--end-ms", type=int, required=True, help="Last ROS acquisition time to include")
    parser.add_argument("--step-ms", type=int, default=200, help="Minimum interval between chosen acquisitions")
    parser.add_argument("--site", default="Small warehouse")
    parser.add_argument("--map-topic", default="/rbw/perception_map")
    parser.add_argument("--tf-topic", default="/rbw/perception_tf")
    parser.add_argument("--rgb-topic", default="/depth_camera/image_raw")
    parser.add_argument("--depth-topic", default="/depth_camera/depth")
    parser.add_argument("--info-topic", default="/depth_camera/camera_info")
    parser.add_argument("--lidar-topic", default="/lidar_3d/points")
    parser.add_argument("--map-frame", default="perception_map")
    parser.add_argument("--depth-frame", default="depth_camera_depth_optical_frame")
    parser.add_argument("--base-frame", default="base_footprint")
    parser.add_argument("--odom-frame", default="odom")
    parser.add_argument("--crossing-mask", action="store_true", help="Measure the orange Gazebo crossing jacket")
    args = parser.parse_args()
    if not 0 <= args.start_ms < args.end_ms <= args.start_ms + 90_000 or args.step_ms < 1:
        parser.error("Use a positive step and a recording window of up to 90 seconds")
    capture = build_capture(args)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(capture, file, separators=(",", ":"), allow_nan=False)
    print(f"Exported {len(capture['frames'])} frames to {args.output}")


if __name__ == "__main__":
    main()
