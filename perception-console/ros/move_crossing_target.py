"""Move the warehouse fixture target and save measured Gazebo poses for scoring."""

import argparse
from collections import deque
import json
from pathlib import Path
import time

from gz.msgs10.pose_v_pb2 import Pose_V
from gz.transport13 import Node as GazeboNode
import rclpy
from ros_gz_interfaces.msg import Entity
from ros_gz_interfaces.srv import SetEntityPose


WORLD = "/world/small_warehouse"
TARGET = "rbw_slam_crossing"
X = 4.10
START_Y = 3.25
END_Y = -1.10
DURATION_S = 8.5


def run(output, ready):
    arrivals = deque(maxlen=32)
    gazebo = GazeboNode()
    if not gazebo.subscribe(Pose_V, WORLD + "/dynamic_pose/info", arrivals.append):
        raise RuntimeError("Unable to subscribe to Gazebo model poses")
    node = rclpy.create_node("rbw_crossing_fixture")
    client = node.create_client(SetEntityPose, WORLD + "/set_pose")
    start = None
    last = 0
    next_pose = 0
    trace = []
    pending = None
    deadline = time.monotonic() + 45
    try:
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.02)
            if pending and pending.done():
                if not pending.result().success:
                    raise RuntimeError("Gazebo rejected the fixture move")
                pending = None
            if not arrivals or not client.service_is_ready():
                continue
            message = arrivals[-1]
            stamp = message.header.stamp.sec * 1_000_000_000 + message.header.stamp.nsec
            if stamp <= last:
                continue
            pose = next((item.position for item in message.pose if item.name == TARGET), None)
            if pose is None:
                continue
            last = stamp
            if start is None:
                start = stamp
                if ready is not None:
                    ready.write_text(str(stamp // 1_000_000) + "\n", encoding="utf-8")
            elapsed = (stamp - start) / 1_000_000_000
            trace.append([stamp, pose.x, pose.y, pose.z])
            if elapsed >= DURATION_S and pending is None:
                break
            if pending is None and stamp >= next_pose:
                fraction = min(1.0, max(0.0, (elapsed - 1) / 6))
                request = SetEntityPose.Request()
                request.entity.name = TARGET
                request.entity.type = Entity.MODEL
                request.pose.position.x = X
                request.pose.position.y = START_Y + fraction * (END_Y - START_Y)
                request.pose.orientation.w = 1.0
                pending = client.call_async(request)
                next_pose = stamp + 80_000_000
        if not trace or elapsed < DURATION_S or min(pose[2] for pose in trace) > END_Y + 0.05:
            raise RuntimeError("The recorded target did not finish its crossing")
        output.write_text(json.dumps(trace, separators=(",", ":")) + "\n", encoding="utf-8")
    finally:
        node.destroy_node()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ready", type=Path, help="Write the ROS simulation start time in milliseconds")
    args = parser.parse_args()
    rclpy.init()
    try:
        run(args.output, args.ready)
    finally:
        rclpy.try_shutdown()
