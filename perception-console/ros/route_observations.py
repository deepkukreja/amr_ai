"""Read only a guarded warehouse MCAP. Derive obstruction observations in base_link."""
import argparse
from collections import defaultdict
from bisect import bisect_right
from hashlib import file_digest
import json
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import rosbag2_py
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
from scipy.spatial.transform import Rotation
from sensor_msgs_py.point_cloud2 import read_points_numpy

from obstruction_fixture import ObstructionFixture
from stream_ros import camera_preview

PREFIX = "/rbw/doorway/"
VIEWS = ("front", "left", "right", "rear")
LIDAR = PREFIX + "lidar/points"
ODOM = "/diff_drive_controller/odom"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def rig(path):
    sensors = ElementTree.parse(path).findall("./gazebo[@reference='base_link']/sensor")
    mounts, infos = {}, {}
    for sensor in sensors:
        topic = sensor.findtext("topic", "")
        if topic.startswith(PREFIX):
            assert topic not in mounts
            xyz = np.array(sensor.findtext("pose").split(), dtype=float)
            mounts[topic] = xyz[:3], Rotation.from_euler("xyz", xyz[3:])
            if sensor.get("type") == "camera":
                infos[topic] = sensor.findtext("camera/camera_info_topic")
    assert set(infos) == {PREFIX + view for view in VIEWS}
    return mounts, infos


def read_bag(bag, topics, window):
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(bag), storage_id="mcap"),
                rosbag2_py.ConverterOptions("", ""))
    types = {t.name: get_message(t.type) for t in reader.get_all_topics_and_types() if t.name in topics}
    assert topics <= types.keys(), topics - types.keys()
    groups = defaultdict(dict)
    repeated_wheels = []
    while reader.has_next():
        topic, raw, _ = reader.read_next()
        if topic not in topics:
            continue
        msg = deserialize_message(raw, types[topic])
        stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
        if window and not window[0] <= stamp <= window[1]:
            continue
        if topic == ODOM and topic in groups[stamp]:
            previous = groups[stamp][topic].twist.twist
            current = msg.twist.twist
            if not np.allclose([previous.linear.x, previous.angular.z], [current.linear.x, current.angular.z],
                               rtol=0, atol=1e-9):
                raise ValueError(f"Conflicting wheel samples at {stamp}")
            repeated_wheels.append(stamp)
            continue
        assert topic not in groups[stamp], (stamp, topic)
        groups[stamp][topic] = msg
    return groups, repeated_wheels


def view(image, info, mount):
    assert image.header == info.header and (image.width, image.height) == (info.width, info.height)
    assert not any(info.d) and not info.roi.width and not info.roi.height
    preview = camera_preview(image)
    k = np.array(info.k).reshape(3, 3)
    assert np.isfinite(k).all() and min(k[0, 0], k[1, 1]) > 0
    k *= np.array([preview["width"]/info.width, preview["height"]/info.height, 1])[:, None]
    offset, rotation = mount
    def optical(points):
        # Gazebo camera link is forward/left/up. Convert to right/down/forward.
        local = rotation.inv().apply(points-offset)
        return local[:, [1, 2, 0]] * [-1, -1, 1]
    return preview, k, optical


def project_group(group, mounts, infos, model, run, index, detector):
    views = [view(group[name], group[info], mounts[name]) for name, info in infos.items()]
    camera, intrinsics, _ = views[0]
    ms = camera["stampMs"]
    scan = group[LIDAR]
    values = read_points_numpy(scan, field_names=("x", "y", "z"), skip_nans=True)
    values = values[np.isfinite(values).all(axis=1)]
    offset, rotation = mounts[PREFIX+"lidar"]
    xyz = rotation.apply(values) + offset
    # Restrict to the local aisle. Preserve angular sampling of close returns.
    xyz = xyz[np.linalg.norm(xyz[:, :2], axis=1) <= 3]
    xyz = xyz[::max(1, int(np.ceil(len(xyz)/1000)))]
    cloud = dict(frame="base_link", stampMs=ms, points=xyz.round(4).tolist())
    frame = dict(version=1, source="ROS_SENSOR_FIXTURE", mode="SIMULATION", clock="ROS_SIM",
                 session=run["run_id"], site=run["site"]["id"], frame="base_link",
                 stampMs=ms, sequence=index+1, cloud=cloud, camera=camera,
                 occupancy=dict(width=1, height=1, origin=[0, 0], resolution=1, yaw=0, cells=[-1]))
    if detector is None:
        detector = ObstructionFixture(intrinsics, camera["frame"], model)
    # A fixed body-relative forward corridor for association only. No planner output.
    local = dict(frame, pose=dict(x=0, y=0, yaw=0, stampMs=ms),
                 plan=dict(frame="base_link", stampMs=ms, points=[[0, 0, 0], [1.8, 0, 0]]))
    frame["obstruction"] = detector.observe(local, views, include_range=True)
    frame["camera"] = local["camera"]
    return frame, detector


def observe(root, out):
    incident = (root/"incident.json").is_file()
    meta = root/("report.json" if incident else "integration.json")
    run = json.loads(meta.read_bytes())
    window = None
    if incident:
        events = run["incident"]
        window = [int((events["stop_request"]["sim_observed_s"]-2)*1e9),
                  int((events["clear"]["sim_observed_s"]+2)*1e9)]
        identity = run["incident_identity"]
        run = dict(identity, mission_id="receiving_to_storage:"+identity["run_id"], goal=run["goals"][0])
    assert run["route"]["id"] == "receiving_to_storage" and run["profile"]["supervised"]
    model = root/"rig_prefix/share/rlai_description/urdf/robot.urdf.xacro"
    mounts, infos = rig(model)
    bag = root/"rig_bag"
    topics = set(infos) | set(infos.values()) | {LIDAR}
    groups, repeated_wheels = read_bag(bag, topics | {ODOM}, window)
    odometry = sorted(t for t, group in groups.items() if ODOM in group)
    wheels = {}
    for t in odometry:
        twist = groups[t].pop(ODOM).twist.twist
        wheels[t] = dict(stampNs=t, speed=twist.linear.x, turn=twist.angular.z)
        if not groups[t]:
            del groups[t]
    stamps = sorted(stamp for stamp, group in groups.items() if group.keys() == topics)
    assert len(stamps) >= 2
    frames, detector = [], None
    for index, stamp in enumerate(stamps):
        group = groups.pop(stamp)
        if index and stamp-stamps[index-1] > 300_000_000:
            detector = None
        frame, detector = project_group(group, mounts, infos, model, run, index, detector)
        cursor = bisect_right(odometry, stamp)
        frame["wheel"] = None
        if cursor and stamp-odometry[cursor-1] <= 100_000_000:
            frame["wheel"] = wheels[odometry[cursor-1]]
        frame["acquisitionNs"] = stamp
        frames.append(frame)
    report = dict(run_id=run["run_id"], mission_id=run["mission_id"], goal=run["goal"],
                  integration_sha256=digest(meta), rig_sha256=digest(model),
                  bags={f.name: digest(f) for f in sorted(bag.glob("*.mcap"))},
                  window_ns=window, repeated_wheel_ns=repeated_wheels,
                  complete_sets=len(stamps), incomplete_sets=len(groups), first_ns=stamps[0],
                  last_ns=stamps[-1], max_gap_ns=max(np.diff(stamps).tolist()),
                  moving_sets=sum(bool(f["wheel"] and abs(f["wheel"]["speed"]) > .05) for f in frames),
                  missing_wheel_sets=sum(f["wheel"] is None for f in frames),
                  observed_ms=[f["stampMs"] for f in frames if f["obstruction"]])
    out.mkdir(parents=True, exist_ok=False)
    (out/"frames.json").write_text(json.dumps(frames))
    report["frames_sha256"] = digest(out/"frames.json")
    (out/"observations.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({k: v for k, v in report.items() if k != "goal"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    observe(args.root, args.output)
