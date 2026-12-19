"""Offline kinematic integration control. No ROS graph, device, socket or command publisher."""
import argparse
import base64
from hashlib import sha256
import importlib.util
import json
from math import cos, sin, pi, tan
from pathlib import Path
import sys
from uuid import uuid4

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros"))
from obstruction_fixture import ObstructionFixture
from route_stop import stopped_frames

CORE_SHA = "6878bdddad2dd99a4c3599fb1b308c09f581ac0d276898f5507467393491b955"
MOUNTS = dict(front=(.25, 0, 0), left=(0, .24, pi/2), right=(0, -.24, -pi/2), rear=(-.25, 0, pi))
K = np.array([[80/tan(.725), 0, 80], [0, 80/tan(.725), 48], [0, 0, 1]])
DT = .05


def supervisor_class(file):
    source = file.read_bytes()
    if sha256(source).hexdigest() != CORE_SHA:
        raise ValueError("Use the verified simulation supervisor revision")
    spec = importlib.util.spec_from_file_location("route_control_core", file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    exec(compile(source, str(file), "exec"), module.__dict__)
    return module.Supervisor


def sensor_set(ms, x, present):
    # Vertical panel across the aisle, front face at x=1.6. The far wall is at 5 m.
    distance = 1.6-x
    points = []
    for degree in range(-30, 31):
        slope = tan(degree*pi/180)
        near = present and abs((distance-.1)*slope) <= .23
        depth = distance if near else 5-x
        for pitch in (-.22, -.14, -.06, .02, .10):
            points.append([depth, (depth-.1)*slope, .92+(depth-.1)*tan(pitch)/cos(degree*pi/180)])
    views = []
    for name, (dx, dy, yaw) in MOUNTS.items():
        def optical(points, dx=dx, dy=dy, yaw=yaw):
            u, v, z = (np.asarray(points)-[dx, dy, .92]).T
            return np.column_stack([sin(yaw)*u-cos(yaw)*v, -z, cos(yaw)*u+sin(yaw)*v])
        image = np.full((96, 160, 3), 100, dtype=np.uint8)
        if present:
            corners = optical([[distance, y, z] for y in (-.23, .23) for z in (.1, 1.35)])
            if np.all(corners[:, 2] > .08):
                uv = np.rint((corners @ K.T)[:, :2]/corners[:, 2:]).astype(np.int32)
                cv2.fillConvexPoly(image, cv2.convexHull(uv), (200, 190, 20))
        ok, jpg = cv2.imencode(".jpg", image)
        assert ok
        camera = dict(frame="synthetic/"+name, stampMs=ms, width=160, height=96,
                      jpeg=base64.b64encode(jpg).decode(), overlay="unavailable", segments=[])
        views.append((camera, K, optical))
    return points, views


def simulate(supervisor, authorize=True, missing=False):
    session = uuid4().hex
    run = dict(run_id=session, simulation_kind="kinematic", mission_id="receiving_to_storage:"+session,
               route=dict(id="receiving_to_storage"), supervisor=dict(first_inhibit=None),
               goal=dict(id=uuid4().hex, admission=dict(accepted=False, sim_observed_s=0), terminal=None))
    guard = supervisor(command_timeout=.2)
    def acquire(t):
        grant = guard.acquire(owner="route_test", source="AUTONOMY", duration=1., now=t)
        assert grant.ok
        return grant.token
    token = acquire(0.)
    run["goal"]["admission"]["accepted"] = True
    detector = ObstructionFixture(K, "synthetic/front", Path(__file__))
    x = speed = 0.
    held = False
    clears = 0
    frames, trace = [], []
    result = dict(run=run, core_sha256=CORE_SHA, control_period_ms=50, sensing_period_ms=200,
                  object_insert_ms=1200, object_remove_ms=11400, authorization=authorize,
                  missing_after_removal=missing)
    for step in range(480):
        ms, t = step*50, step*DT
        present = 1200 <= ms < 11400
        if present:
            assert x+.31 < 1.6
        if step % 4 == 0:
            points, views = sensor_set(ms, x, present)
            if missing and ms >= 11400:
                points = []
            cloud = dict(frame="base_link", stampMs=ms, points=points)
            frame = dict(version=1, session=session, site="Receiving to Storage - kinematic simulation",
                         source="ROS_SENSOR_FIXTURE", mode="SIMULATION", clock="ROS_SIM", stampMs=ms,
                         frame="base_link", cloud=cloud, camera=views[0][0], sequence=len(frames)+1,
                         occupancy=dict(width=1, height=1, origin=[0, 0], resolution=1, yaw=0, cells=[-1]),
                         acquisitionNs=ms*10**6, wheel=dict(stampNs=ms*10**6, speed=speed, turn=0))
            probe = dict(frame, pose=dict(x=0, y=0, yaw=0, stampMs=ms),
                         plan=dict(frame="base_link", stampMs=ms, points=[[0, 0, 0], [1.8, 0, 0]]))
            observation = detector.observe(probe, views, include_range=True)
            frame.update(camera=probe["camera"], obstruction=observation)
            frames.append(frame)
            if observation and not held:
                assert speed > .05
                guard.set_stop(True, t)
                held = True
                result["stop_ms"] = ms
            if held:
                # Require actual far returns through the center, not just loss of detection.
                corridor = [px for px, py, _ in points if abs(py) < .3]
                clears = clears+1 if len(corridor) >= 10 and min(corridor) > 2 and not observation else 0
                if speed == 0:
                    result.setdefault("standstill_ms", ms)
                    result.setdefault("clearance_m", round(1.6-x-.31, 4))
                if clears == 3 and speed == 0:
                    result["confirmed_clear_ms"] = ms
                    assert guard.tick(t).state == "STOPPED"
                    if authorize:
                        guard.set_stop(False, t)
                        assert not guard.renew(token, duration=1., now=t)
                        token = acquire(t)
                        result["fresh_lease_ms"] = ms
                        held = False
        if not held:
            if x >= 1.97 and speed == 0:
                assert guard.release(token, t)
                assert guard.tick(t).linear == 0
                result["arrival_ms"] = ms
                run["goal"]["terminal"] = dict(sim_observed_s=t)
                break
            assert guard.renew(token, duration=1., now=t)
            request = .25 if x < 1.94 else 0.
            assert guard.command(token=token, sequence=step+1, twist=(request, 0., 0., 0., 0., 0.),
                                 issued_at=t, valid_for=.2, now=t, wall_now=t)
        decision = guard.tick(t)
        if held:
            assert decision.state == "STOPPED" and decision.linear == 0
        trace.append([ms, round(x, 5), round(speed, 5), decision.linear, decision.state])
        speed = round(speed + max(-DT, min(DT, decision.linear-speed)), 6)
        x += speed*DT
    result.update(final_x_m=round(x, 5), final_speed=speed, final_state=guard.tick(t).state,
                  synchronized_ticks=len(frames), trace_sha256=sha256(json.dumps(trace).encode()).hexdigest())
    assert result["stop_ms"] < result["standstill_ms"] < 11400 and result["clearance_m"] > 0
    if authorize and not missing:
        assert 11400 < result["confirmed_clear_ms"] == result["fresh_lease_ms"] < result["arrival_ms"]
        assert abs(x-2) <= .03 and speed == 0 and result["final_state"] == "IDLE"
    else:
        assert speed == 0 and held and "arrival_ms" not in result
    return result, frames, trace


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("core", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    core = supervisor_class(args.core)
    result, frames, trace = simulate(core)
    recording = json.dumps(frames).encode()
    digest = sha256(recording).hexdigest()
    stopped = stopped_frames(result["run"], frames, digest)
    assert stopped
    result["recording_sha256"] = digest
    result["controls"] = [simulate(core, authorize=False)[0], simulate(core, missing=True)[0]]
    (args.out/"capture").mkdir(parents=True, exist_ok=False)
    (args.out/"observations.json").write_bytes(recording)
    (args.out/"trace.json").write_text(json.dumps(trace))
    (args.out/"capture/replay.json").write_text(json.dumps(dict(frames=stopped)))
    (args.out/"result.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result))
