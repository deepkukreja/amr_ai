#!/usr/bin/env python3
"""Capture calibrated Gazebo sensor frames on a shared recording timeline."""
import argparse
from collections import deque
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
import time
from xml.etree import ElementTree

from geometry_msgs.msg import PoseStamped, TransformStamped
from gz.msgs10.pose_v_pb2 import Pose_V
from gz.transport13 import Node as GazeboNode
from nav_msgs.msg import OccupancyGrid, Path as RosPath
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.time import Time
from ros_gz_interfaces.msg import Entity
from ros_gz_interfaces.srv import SetEntityPose
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

from stream_ros import StreamReader, milliseconds, replace_snapshot, yaw_of


WORLD = "/world/rbw_doorway"
TOPICS = "/rbw/doorway"
BASE = "fixture_base"
MAP = "map"


def make_map(world_path):
    visuals = ElementTree.parse(world_path).findall("./world/model[@name='site']/link/visual")
    rectangles = []
    for visual in visuals:
        if not visual.attrib["name"].startswith(("wall_", "obstacle_")):
            continue
        x, y, *_ = map(float, visual.findtext("pose").split())
        width, height, _ = map(float, visual.findtext("geometry/box/size").split())
        rectangles.append((x, y, width / 2, height / 2))
    grid = OccupancyGrid()
    grid.header.frame_id = MAP
    grid.info.resolution = 0.25
    grid.info.width, grid.info.height = 72, 48
    grid.info.origin.position.x, grid.info.origin.position.y = -9.0, -6.0
    grid.info.origin.orientation.w = 1.0
    cells = []
    for row in range(grid.info.height):
        y = -6 + (row + 0.5) * 0.25
        for column in range(grid.info.width):
            x = -9 + (column + 0.5) * 0.25
            occupied = any(abs(x - cx) <= hx + 0.125 and abs(y - cy) <= hy + 0.125
                           for cx, cy, hx, hy in rectangles)
            cells.append(100 if occupied else 0 if -8 < x < 8.5 and abs(y) < 4 else -1)
    grid.data = cells
    return grid


def positions(elapsed):
    x = min(0.55, -4.4 + elapsed * 0.45)
    if elapsed >= 16:
        x = min(4.55, 0.55 + (elapsed - 16) * 0.58)
    crossing_y = max(-2.5, min(2.5, 2.5 - (elapsed - 10.5) * 1.04))
    return (x, 0.0), (2.55, crossing_y)


class Fixture(Node):
    def __init__(self, world_path):
        super().__init__("doorway_fixture")
        self.gz = GazeboNode()
        self.poses = deque(maxlen=5)
        if not self.gz.subscribe(Pose_V, WORLD + "/dynamic_pose/info", self.poses.append):
            raise RuntimeError("Unable to subscribe to Gazebo model poses")
        self.pose_pub = TransformBroadcaster(self)
        self.pose_client = self.create_client(SetEntityPose, WORLD + "/set_pose")
        self.pending_moves = []
        self.move_deadline = 0
        self.rig_pub = StaticTransformBroadcaster(self)
        self.map_pub = self.create_publisher(OccupancyGrid, TOPICS + "/map",
                                             QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.route_pub = self.create_publisher(RosPath, TOPICS + "/route", 5)
        self.map = make_map(world_path)
        self.seen_frames = set()
        self.last_pose_ns = 0
        self.next_route_ns = 0
        self.truth = deque(maxlen=6000)

    def move(self, elapsed, unfamiliar=False):
        if any(not future.done() for future in self.pending_moves):
            if time.monotonic() >= self.move_deadline:
                raise RuntimeError("Gazebo ROS pose service did not respond")
            return False
        if any(not future.result().success for future in self.pending_moves):
            raise RuntimeError("Gazebo rejected the fixture pose update")
        if not self.pose_client.service_is_ready():
            return False
        self.pending_moves = []
        rig, crossing = positions(elapsed)
        if unfamiliar and elapsed >= 12.9:
            crossing = (crossing[0], max(-2.5, -1.5 * max(0.0, elapsed - 16.1)))
        for name, (x, y) in zip(("rbw_rig", "rbw_crossing"), (rig, crossing)):
            request = SetEntityPose.Request()
            request.entity.name, request.entity.type = name, Entity.MODEL
            request.pose.position.x, request.pose.position.y = x, y
            request.pose.orientation.w = 1.0
            self.pending_moves.append(self.pose_client.call_async(request))
        self.move_deadline = time.monotonic() + 6
        return True

    def configure_transforms(self, camera, cloud):
        for source, optical in [(camera, True), (cloud, False)]:
            child = source.header.frame_id
            if not child or child in self.seen_frames:
                continue
            self.seen_frames.add(child)
            transform = TransformStamped()
            transform.header.frame_id, transform.child_frame_id = BASE, child
            transform.header.stamp = source.header.stamp
            transform.transform.translation.x = 0.25 if optical else 0.1
            transform.transform.translation.z = 0.92
            rotation = transform.transform.rotation
            if optical:
                # Optical basis expressed in the Gazebo body frame: right, down, forward.
                rotation.x, rotation.y, rotation.z, rotation.w = -0.5, 0.5, -0.5, 0.5
            else:
                rotation.w = 1.0
            self.rig_pub.sendTransform(transform)

    def publish_state(self):
        if not self.poses:
            return
        message = self.poses[-1]
        stamp = message.header.stamp
        stamp_ns = stamp.sec * 1_000_000_000 + stamp.nsec
        if stamp_ns <= self.last_pose_ns:
            return
        models = {model.name: model for model in message.pose}
        if not {"rbw_rig", "rbw_crossing"}.issubset(models):
            return
        rig, crossing = models["rbw_rig"], models["rbw_crossing"]
        transform = TransformStamped()
        transform.header.frame_id, transform.child_frame_id = MAP, BASE
        transform.header.stamp = Time(nanoseconds=stamp_ns).to_msg()
        for axis in "xyz":
            setattr(transform.transform.translation, axis, getattr(rig.position, axis))
        for axis in "xyzw":
            setattr(transform.transform.rotation, axis, getattr(rig.orientation, axis))
        self.pose_pub.sendTransform(transform)
        self.last_pose_ns = stamp_ns
        self.truth.append({"stampMs": stamp_ns // 1_000_000, "rig": [rig.position.x, rig.position.y],
                           "crossing": [crossing.position.x, crossing.position.y]})
        if stamp_ns < self.next_route_ns:
            return
        self.next_route_ns = stamp_ns + 60_000_000
        if not self.map.header.stamp.sec:
            self.map.header.stamp = transform.header.stamp
            self.map_pub.publish(self.map)
        path = RosPath()
        path.header = transform.header
        for index in range(21):
            pose = PoseStamped()
            pose.header = path.header
            pose.pose.position.x = rig.position.x + (6.0 - rig.position.x) * index / 20
            pose.pose.orientation.w = 1.0
            path.poses.append(pose)
        self.route_pub.publish(path)


def timed_sample(reader, stamp, omit_camera):
    """Use the LiDAR acquisition clock, with time-aligned pose and camera."""
    cloud = reader.cloud(MAP, stamp)
    if not cloud or cloud["stampMs"] != stamp:
        return None
    camera = reader.camera(MAP, stamp)
    plan = reader.route(MAP, stamp)
    pose = reader.get_tf(MAP, BASE, Time(nanoseconds=stamp * 1_000_000, clock_type=reader.get_clock().clock_type))
    if pose is None:
        return None
    if camera and camera["stampMs"] < stamp - 100:
        camera = None
    drop = omit_camera or not camera
    return {
        "version": 1, "source": "ROS_SENSOR_FIXTURE", "clock": "ROS_SIM", "mode": "SIMULATION",
        "session": reader.session, "sequence": reader.sequence, "site": "Warehouse doorway · Gazebo",
        "frame": MAP, "stampMs": stamp, "robotModel": "d3-prototype", "occupancy": reader.map_data,
        "pose": {"x": pose.transform.translation.x, "y": pose.transform.translation.y,
                 "yaw": yaw_of(pose.transform.rotation), "stampMs": stamp},
        "cloud": cloud, "camera": None if drop else camera, "plan": plan,
        "sensors": [
            {"id": "lidar", "name": "LiDAR", "status": "fresh", "stampMs": stamp, "ageMs": 0},
            {"id": "rgbd", "name": "Front camera", "status": "unavailable" if drop else "fresh",
             "stampMs": None if drop else camera["stampMs"], "ageMs": None if drop else stamp - camera["stampMs"]},
        ],
    }


def capture(world_path, output, live_obstruction=None):
    fixture = Fixture(world_path)
    reader = StreamReader(SimpleNamespace(map_topic=TOPICS + "/map", plan_topic=TOPICS + "/route", base_frame=BASE,
                                          lidar_topic=TOPICS + "/lidar/points", camera_topic=TOPICS + "/front",
                                          camera_info=TOPICS + "/info"))
    executor = SingleThreadedExecutor()
    executor.add_node(fixture)
    executor.add_node(reader)
    start = None
    next_move = 0
    last_stamp = 0
    frames = []
    start_wall = time.monotonic()
    obstruction = None
    try:
        while time.monotonic() - start_wall < 130:
            executor.spin_once(timeout_sec=0.02)
            fixture.publish_state()
            now = fixture.get_clock().now().nanoseconds // 1_000_000
            if not (fixture.poses and reader.map_data and reader.clouds and reader.images and reader.calibrations):
                continue
            fixture.configure_transforms(reader.images[-1][1], reader.clouds[-1][1])
            if start is None:
                start = now + 600
            if now < start:
                continue
            elapsed = (now - start) / 1000
            if now >= next_move and fixture.move(elapsed, unfamiliar=bool(live_obstruction)):
                next_move = now + 48
            for _, cloud in reader.clouds:
                stamp = milliseconds(cloud.header.stamp)
                if stamp < start or stamp <= last_stamp or now - stamp < 90:
                    continue
                scene_time = (stamp - start) / 1000
                frame = timed_sample(reader, stamp, 18 <= scene_time < 19.2)
                if frame:
                    if live_obstruction:
                        if obstruction is None:
                            from obstruction_fixture import ObstructionFixture

                            obstruction = ObstructionFixture(reader.calibrations[-1][1].k,
                                                             reader.images[-1][1].header.frame_id, world_path)
                        frame["obstruction"] = obstruction.observe(frame)
                        if not replace_snapshot(live_obstruction, frame):
                            raise RuntimeError("Unable to commit the live obstruction snapshot")
                    reader.sequence += 1
                    frames.append(frame)
                    last_stamp = stamp
                    break
            if elapsed >= 24.25:
                break
        if len(frames) < 80 or not frames[0]["camera"] or not frames[-1]["camera"]:
            raise RuntimeError(f"Only {len(frames)} usable frames; check Gazebo bridge and TF")
        if last_stamp - frames[0]["stampMs"] < 23_000:
            raise RuntimeError("Capture did not span the full doorway traversal")
        if not frames[0]["pose"]["x"] < -4 or not frames[-1]["pose"]["x"] > 4:
            raise RuntimeError("Measured Gazebo pose did not complete the indoor-to-yard traversal")
        calibration = reader.calibrations[-1][1]
        revision = hashlib.sha256(world_path.read_bytes()).hexdigest()[:16]
        output.joinpath("replay.json").write_text(json.dumps({
            "version": 1, "mapRevision": revision, "frames": frames,
        }, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        output.joinpath("fixture-truth.json").write_text(json.dumps({
            "startStampMs": start, "poses": list(fixture.truth), "cameraK": list(calibration.k),
        }, allow_nan=False), encoding="utf-8")
        print(f"Captured {len(frames)} LiDAR-anchored frames over {(last_stamp - frames[0]['stampMs']) / 1000:.2f} s")
    finally:
        executor.shutdown()
        reader.destroy_node()
        fixture.destroy_node()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--world", type=Path, default=Path(__file__).with_name("doorway.sdf"))
    parser.add_argument("--live-obstruction", type=Path)
    args, ros_args = parser.parse_known_args()
    if not args.output.is_dir():
        parser.error("Create a fresh output directory before capturing")
    rclpy.init(args=ros_args)
    try:
        capture(args.world, args.output, args.live_obstruction)
    finally:
        rclpy.try_shutdown()
