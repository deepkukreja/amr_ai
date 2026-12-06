"""Check unclassified obstacle decisions and a guarded stop in isolated Gazebo.

The monitor's velocity output terminates at a test subscriber. A separate
guarded motion trial uses the monitor's crossing state to latch the existing
local software stop. The planner refusal check requests a path without motion.
"""

import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time

import rclpy
from geometry_msgs.msg import Twist, TwistStamped
from lifecycle_msgs.msg import Transition
from lifecycle_msgs.srv import ChangeState
from nav2_msgs.action import ComputePathToPose, NavigateToPose
from nav2_msgs.msg import CollisionMonitorState
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from rcl_interfaces.srv import SetParameters
from rlai_motion_interfaces.msg import SupervisorStatus
from rlai_motion_supervisor.preflight import prepare_localization
from sensor_msgs.msg import LaserScan
from std_srvs.srv import SetBool


MONITOR_PARAMS = """obstacle_probe_monitor:
  ros__parameters:
    use_sim_time: true
    base_frame_id: base_footprint
    odom_frame_id: odom
    cmd_vel_in_topic: /obstacle_probe/request
    cmd_vel_out_topic: /obstacle_probe/output
    state_topic: /obstacle_probe/state
    source_timeout: 0.6
    base_shift_correction: false
    polygons: [CrossingZone]
    CrossingZone:
      type: polygon
      points: "[[0.20, 0.65], [1.55, 0.65], [1.55, -0.65], [0.20, -0.65]]"
      action_type: stop
      min_points: 4
    observation_sources: [scan]
    scan:
      type: scan
      topic: /scan
"""


def gazebo_service(service, request_type, request):
    result = subprocess.run(
        ["gz", "service", "-s", f"/world/small_warehouse/{service}",
         "--reqtype", f"gz.msgs.{request_type}", "--reptype", "gz.msgs.Boolean",
         "--timeout", "4000", "--req", request],
        text=True, capture_output=True, timeout=6, check=True,
    )
    if "data: true" not in result.stdout:
        raise RuntimeError(f"Gazebo {service} did not acknowledge: {result.stdout}")


def place_model(directory, name, pose, geometry):
    path = directory / f"{name}.sdf"
    path.write_text(f"""<sdf version="1.11"><model name="{name}"><static>true</static>
<pose>{pose}</pose><link name="body">
<collision name="collision"><geometry>{geometry}</geometry></collision>
<visual name="visual"><geometry>{geometry}</geometry></visual>
</link></model></sdf>""", encoding="utf-8")
    gazebo_service("create", "EntityFactory", f"sdf_filename: {json.dumps(str(path))} allow_renaming: false")


def wait(node, predicate, description, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.05)
        if predicate():
            return
    raise RuntimeError(f"Timed out: {description}")


def completed(node, future, description):
    wait(node, future.done, description)
    return future.result()


def planner_request(node, planner, x, y):
    request = ComputePathToPose.Goal()
    request.planner_id = "GridBased"
    request.goal.header.frame_id = "map"
    request.goal.header.stamp = node.get_clock().now().to_msg()
    request.goal.pose.position.x, request.goal.pose.position.y = x, y
    request.goal.pose.orientation.w = 1.0
    handle = completed(node, planner.send_goal_async(request), "planner accepted request")
    if not handle.accepted:
        raise RuntimeError("Planner rejected the request")
    return completed(node, handle.get_result_async(), "planner returned result")


def occupied_goal(costmap):
    if costmap is None:
        return None
    metadata = costmap.info
    origin = metadata.origin.position
    candidates = []
    for row in range(metadata.height):
        y = origin.y + (row + 0.5) * metadata.resolution
        if abs(y) > 0.26:
            continue
        for column in range(metadata.width):
            x = origin.x + (column + 0.5) * metadata.resolution
            if abs(x - 1.7) <= 0.23 and costmap.data[row * metadata.width + column] == 100:
                candidates.append((x, y))
    return min(candidates, key=lambda pose: math.hypot(pose[0] - 1.7, pose[1]), default=None)


def guarded_yield(node, directory, crossing_detected):
    samples, commands, statuses = [], [], []

    def odometry(message):
        point, velocity = message.pose.pose.position, message.twist.twist
        stamp = message.header.stamp.sec + message.header.stamp.nanosec / 1e9
        samples.append((stamp, point.x, point.y, velocity.linear.x, velocity.angular.z))

    node.create_subscription(Odometry, "/gazebo/ground_truth/odom", odometry, qos_profile_sensor_data)
    node.create_subscription(TwistStamped, "/diff_drive_controller/cmd_vel",
                             lambda message: commands.append((message.twist.linear.x, message.twist.angular.z)), 10)
    node.create_subscription(SupervisorStatus, "/motion_supervisor/status", statuses.append, 10)
    stop = node.create_client(SetBool, "/motion_supervisor/set_stop")
    navigate = ActionClient(node, NavigateToPose, "/navigate_to_pose")
    wait(node, lambda: samples and commands and statuses and stop.service_is_ready() and navigate.server_is_ready(),
         "guarded motion interfaces")
    publishers = node.get_publishers_info_by_topic("/diff_drive_controller/cmd_vel")
    assert [publisher.node_name for publisher in publishers] == ["motion_supervisor"]
    _, start_x, start_y, _, _ = samples[-1]
    actor_x = start_x + 1.4
    name = "unlabelled_guarded_crossing"
    place_model(directory, name, f"{actor_x} {start_y + 1.15} 0.8 0 0 0",
                "<cylinder><radius>0.22</radius><length>1.6</length></cylinder>")
    prepare_localization(node)
    request = NavigateToPose.Goal()
    request.pose.header.frame_id = "map"
    request.pose.header.stamp = node.get_clock().now().to_msg()
    request.pose.pose.position.x = 3.8
    request.pose.pose.orientation.w = 1.0
    handle = completed(node, navigate.send_goal_async(request), "guarded goal")
    assert handle.accepted, "Guarded goal rejected"
    result = handle.get_result_async()
    stop_request = SetBool.Request(data=True)
    stopped = False

    def stationary():
        recent = samples[-12:]
        return (len(recent) == 12 and recent[-1][0] - recent[0][0] > 0.15
                and all(abs(speed) < 0.005 and abs(turn) < 0.02 for _, _, _, speed, turn in recent))

    try:
        wait(node, lambda: samples[-1][1] - start_x >= 0.23 and samples[-1][3] > 0.055
             and not result.done(), "robot moving toward crossing", 25)
        assert not crossing_detected(), "The crossing zone was occupied before actor motion"
        gazebo_service("set_pose", "Pose", f'name: "{name}" position {{x: {actor_x} y: {start_y} z: 0.8}} orientation {{w: 1.0}}')
        wait(node, crossing_detected, "crossing enters the monitor stop zone")
        observed = samples[-1][0]
        after_signal = len(commands)
        stopped = completed(node, stop.call_async(stop_request), "local software stop acknowledgement").success
        assert stopped
        wait(node, lambda: statuses[-1].state == "STOPPED" and (0.0, 0.0) in commands[after_signal:]
             and stationary(), "zero drive command and Gazebo standstill", 15)
        standstill_s = samples[-1][0] - observed
        assert completed(node, result, "stopped guarded goal settles").status == 6
        clearance = min(math.hypot(actor_x - x, start_y - y) - 0.22 - math.hypot(0.31, 0.26)
                        for _, x, y, _, _ in samples)
        assert clearance > 0.10, "Guarded crossing did not maintain the declared padded clearance"
        gazebo_service("remove", "Entity", f'name: "{name}" type: MODEL')
        before_clearance = len(commands)
        until = samples[-1][0] + 0.5
        wait(node, lambda: samples[-1][0] >= until and not crossing_detected(), "fresh clear scan and post-stop hold")
        assert statuses[-1].state == "STOPPED" and stationary()
        assert commands[before_clearance:] and all(command == (0.0, 0.0) for command in commands[before_clearance:])
        return {"standstill_after_observed_stop_sim_s": standstill_s,
                "min_conservative_padded_clearance_m": clearance, "automatic_restart": False}
    finally:
        if not stopped:
            completed(node, stop.call_async(stop_request), "test cleanup stop")


def verify(node, directory, launch):
    costmap = None
    scan = None
    monitor_state = None
    outputs = []
    positions = []

    def update_costmap(message):
        nonlocal costmap
        costmap = message

    def update_scan(message):
        nonlocal scan
        scan = message

    def update_monitor_state(message):
        nonlocal monitor_state
        monitor_state = message

    node.create_subscription(OccupancyGrid, "/global_costmap/costmap", update_costmap,
                             QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    node.create_subscription(LaserScan, "/scan", update_scan, qos_profile_sensor_data)
    node.create_subscription(CollisionMonitorState, "/obstacle_probe/state", update_monitor_state, 10)
    node.create_subscription(Twist, "/obstacle_probe/output", lambda message: outputs.append(message.linear.x), 10)
    node.create_subscription(Odometry, "/gazebo/ground_truth/odom",
                             lambda message: positions.append((message.pose.pose.position.x, message.pose.pose.position.y)),
                             qos_profile_sensor_data)
    publisher = node.create_publisher(Twist, "/obstacle_probe/request", 10)
    request = Twist()
    request.linear.x = 0.2
    node.create_timer(0.1, lambda: publisher.publish(request))
    planner = ActionClient(node, ComputePathToPose, "/compute_path_to_pose")
    settings = node.create_client(SetParameters, "/planner_server/set_parameters")
    config = directory / "collision-monitor.yaml"
    config.write_text(MONITOR_PARAMS, encoding="utf-8")
    launch("monitor", ["ros2", "run", "nav2_collision_monitor", "collision_monitor", "--ros-args",
                       "-r", "__node:=obstacle_probe_monitor", "--params-file", str(config)])
    transition = node.create_client(ChangeState, "/obstacle_probe_monitor/change_state")
    wait(node, lambda: transition.service_is_ready() and scan is not None and costmap is not None
         and positions and planner.server_is_ready() and settings.service_is_ready(),
         "Gazebo scan, odometry, Nav2 costmap and monitor", 75)
    for stage in (Transition.TRANSITION_CONFIGURE, Transition.TRANSITION_ACTIVATE):
        change = ChangeState.Request()
        change.transition.id = stage
        assert completed(node, transition.call_async(change), f"monitor transition {stage}").success
    wait(node, lambda: outputs and outputs[-1] > 0.19, "clear crossing returns the requested velocity")

    blocker = "unlabelled_crossing"
    place_model(directory, blocker, "2.25 2.15 0.8 0 0 0", "<cylinder><radius>0.22</radius><length>1.6</length></cylinder>")
    gazebo_service("set_pose", "Pose", f'name: "{blocker}" position {{x: 2.25 y: 1.0 z: 0.8}} orientation {{w: 1.0}}')
    wait(node, lambda: monitor_state is not None and monitor_state.action_type == CollisionMonitorState.STOP
         and monitor_state.polygon_name == "CrossingZone" and outputs[-1] == 0, "unlabelled crossing produces STOP and zero")
    gazebo_service("set_pose", "Pose", f'name: "{blocker}" position {{x: 2.25 y: -0.15 z: 0.8}} orientation {{w: 1.0}}')
    wait(node, lambda: outputs[-1] > 0.19, "fresh scan clears the crossing")
    gazebo_service("remove", "Entity", f'name: "{blocker}" type: MODEL')

    assert occupied_goal(costmap) is None, "The test goal area must start free"
    place_model(directory, "unlabelled_materials", "3.0 1.0 0.4 0 0 0", "<box><size>0.6 1.5 0.8</size></box>")
    wait(node, lambda: occupied_goal(costmap) is not None, "a live sensor marks the goal area occupied")
    goal = occupied_goal(costmap)
    # Scope these exact-goal and known-space settings to the isolated planner.
    configure = SetParameters.Request(parameters=[
        Parameter("GridBased.tolerance", value=0.0).to_parameter_msg(),
        Parameter("GridBased.allow_unknown", value=False).to_parameter_msg(),
    ])
    results = completed(node, settings.call_async(configure), "set isolated planner limits").results
    assert len(results) == 2 and all(result.successful for result in results)
    denied = planner_request(node, planner, *goal)
    assert denied.status == 6 and not denied.result.path.poses, denied.result
    assert denied.result.error_code in (ComputePathToPose.Result.GOAL_OCCUPIED, ComputePathToPose.Result.NO_VALID_PATH)
    gazebo_service("remove", "Entity", 'name: "unlabelled_materials" type: MODEL')
    wait(node, lambda: occupied_goal(costmap) is None, "fresh scan clears the former goal area")
    restored = planner_request(node, planner, *goal)
    assert restored.status == 4 and restored.result.path.poses, restored.result
    output_subscribers = node.get_subscriptions_info_by_topic("/obstacle_probe/output")
    assert {endpoint.node_name for endpoint in output_subscribers} == {node.get_name()}, "Monitor output reached another consumer"
    assert max(math.dist(positions[0], position) for position in positions) < 0.02, "Stationary fixture moved"
    crossing_motion = guarded_yield(node, directory, lambda: monitor_state is not None
                                    and monitor_state.action_type == CollisionMonitorState.STOP
                                    and monitor_state.polygon_name == "CrossingZone")
    return {
        "crossing": {"requested_m_s": 0.2, "filtered_m_s": 0.0, "cleared_after_fresh_scan": True},
        "occupied_goal": {"map_xy": goal, "planner_error": denied.result.error_code,
                          "path_poses_after_clearance": len(restored.result.path.poses)},
        "guarded_yield": crossing_motion,
        "scope": "Gazebo LiDAR, Nav2 monitor and planner. The test connects the crossing state to the guarded software stop.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", required=True, type=int, choices=range(1, 102), metavar="1..101")
    parser.add_argument("--map", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    os.environ.pop("ROS_LOCALHOST_ONLY", None)
    os.environ.update(ROS_DOMAIN_ID=str(args.domain), ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST",
                      GZ_PARTITION=f"rbw_unclassified_{args.domain}_{os.getpid()}")
    rclpy.init(args=[])
    node = Node("unclassified_obstacle_probe", parameter_overrides=[Parameter("use_sim_time", value=True)])
    children = []
    try:
        with ExitStack() as logs:
            def launch(label, cmd):
                log = logs.enter_context((args.out / f"{label}.log").open("w", encoding="utf-8"))
                children.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))

            # Allow DDS discovery before claiming the domain.
            time.sleep(1)
            if len(node.get_node_names_and_namespaces()) > 1:
                raise RuntimeError("Choose an unused ROS domain")
            launch("gazebo", ["ros2", "launch", "rlai_bringup", "simulation.launch.py",
                              "headless:=true", "world:=small_warehouse", "motion_supervision_enabled:=true",
                              "motion_health_enabled:=true", "use_amcl:=true", f"map_yaml_file:={args.map.resolve()}",
                              "teleop_enabled:=false", "camera_processing_enabled:=false", "depth_camera_enabled:=false"])
            launch("navigation", ["ros2", "launch", "rlai_navigation", "supervised_navigation.launch.py"])
            report = verify(node, args.out, launch)
            (args.out / "verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=2))
    finally:
        for child in reversed(children):
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGINT)
        for child in reversed(children):
            try:
                child.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=6)
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
