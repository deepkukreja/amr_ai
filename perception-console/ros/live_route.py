"""Simulation only. No ROS publishers, goals or motion clients."""
from collections import deque
import json
import os
from pathlib import Path
import sys
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from nav_msgs.msg import Odometry
from sensor_msgs.msg import CameraInfo, Image, PointCloud2

from route_observations import rig, project_group, digest, LIDAR, ODOM


def main(trial, snapshot, root, session):
    assert os.environ["ROS_DOMAIN_ID"] == "101"
    mission = json.loads((root.parent/"mission3.json").read_bytes())
    assert mission["run_id"] == session
    model = root/"rig_prefix/share/rlai_description/urdf/robot.urdf.xacro"
    deadline = time.monotonic()+340
    while not model.exists() and time.monotonic()<deadline:
        time.sleep(.1)
    mounts, infos = rig(model)
    topics = {**dict.fromkeys(infos, Image), **dict.fromkeys(infos.values(), CameraInfo), LIDAR:PointCloud2}
    groups, wheels, frames = {}, deque(maxlen=100), []
    rclpy.init()
    node = rclpy.create_node("rbw_read_only_route", enable_rosout=False, start_parameter_services=False)
    def collect(topic, msg):
        t = msg.header.stamp.sec*10**9+msg.header.stamp.nanosec
        if topic == ODOM:
            v = msg.twist.twist
            wheels.append((t,v.linear.x,v.angular.z))
        else:
            groups.setdefault(t,{})[topic] = msg
            if len(groups)>12:
                del groups[min(groups)]
    for topic, kind in {**topics, ODOM:Odometry}.items():
        node.create_subscription(kind, topic, lambda msg,key=topic: collect(key,msg), qos_profile_sensor_data)
    capture = trial/"capture"
    capture.mkdir(parents=True, exist_ok=False)
    run = dict(run_id=session,site=dict(id="small_warehouse"))
    detector = moved = stop = last = None
    with (root/"replay_ready").open("x") as ready:
        ready.write(session)
    print("Subscribed", flush=True)
    timeline = []
    while time.monotonic()<deadline:
        rclpy.spin_once(node, timeout_sec=.1)
        valid = [t for t,g in groups.items() if len(g)==len(topics) and (last is None or t>last)]
        if not valid:
            continue
        t=max(valid)
        if last and t-last>300_000_000:
            if stop:
                raise RuntimeError("Lost active acquisition")
            detector=None
        last=t
        frame,detector=project_group(groups.pop(t),mounts,infos,model,run,len(frames),detector)
        obs,frame["obstruction"]=frame["obstruction"],None
        try:
            events=json.loads((root/"incident.json").read_bytes())
        except (FileNotFoundError,json.JSONDecodeError):
            events={}
        wheel=max((w for w in wheels if 0<=t-w[0]<=100_000_000),default=None)
        if wheel:
            tick,speed,turn=wheel
            if speed>.05:
                moved=tick//10**6
            if obs and moved and abs(speed)<=.01 and abs(turn)<=.02 and "standstill" in events:
                hold=events["standstill"]
                request=events["stop_request"]
                if (hold["health"]["control_reason"]=="STOP_LATCHED" and events["stop_ack"]["success"]
                    and request["source"]=="fixture_forward_scan" and 0<request["scan"]["forward_m"]<1.55
                    and tick/1e9>=hold["sim_observed_s"] and tick//10**6>=obs["first"]["stampMs"]):
                    if stop is None:
                        stop=dict(missionId="receiving_to_storage:"+session,goalId=request["goal"],
                                  recordingSha256=digest(root.parent/"mission3.json"),simulation="gazebo",
                                  movingMs=moved,stoppedMs=tick//10**6,rangeM=obs["observedRangeM"])
                    if abs(stop["rangeM"]-obs["observedRangeM"])<=.1:
                        frame["obstruction"]=dict(obs,routeStop=dict(stop,wheelMs=tick//10**6,speed=speed,turn=turn))
        frames.append(frame)
        timeline.append(dict(sequence=len(frames),source_ns=t,wall_ns=time.time_ns(),monotonic_ns=time.monotonic_ns(),
                             wheel=wheel,active=bool(frame["obstruction"])))
        tmp=snapshot.with_suffix(".next")
        tmp.write_text(json.dumps(frame))
        for attempt in range(6):
            try:
                tmp.replace(snapshot)
                break
            except PermissionError:
                if attempt==5:
                    raise
                time.sleep(.01)
        if stop and not frame["obstruction"]:
            (capture/"replay.json").write_text(json.dumps(dict(frames=frames)))
            (capture/"timeline.json").write_text(json.dumps(timeline,indent=2))
            assert not obs and "remove_request" in events
            return
    raise TimeoutError("No complete incident")


if __name__=="__main__":
    main(*map(Path,sys.argv[1:4]),sys.argv[4])
