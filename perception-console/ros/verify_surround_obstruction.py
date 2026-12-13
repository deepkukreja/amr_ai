"""Rebuild the four-camera obstruction evidence from the original ROS bag and Fleet receipts."""

import argparse
import base64
from hashlib import file_digest, sha256
import json
from math import cos, hypot, sin
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from rclpy.duration import Duration
from rclpy.time import Time
from tf2_ros import Buffer

from capture_doorway import BASE, MAP, TOPICS
from export_slam_replay import messages, time_ns
from obstruction_fixture import ObstructionFixture
from stream_ros import registered_cloud, transform_points
from surround_camera import ADDITIONAL_CAMERAS, calibrated_view


CAMERAS = ("front", *ADDITIONAL_CAMERAS)
RGB = {name: f"{TOPICS}/{name}" for name in CAMERAS}
INFO = {name: f"{TOPICS}/{name}/info" if name != "front" else f"{TOPICS}/info" for name in CAMERAS}
LIDAR = f"{TOPICS}/lidar/points"


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def raw_inputs(capture, stamps):
    topic_stamps = {topic: set() for topic in (*RGB.values(), *INFO.values(), LIDAR)}
    pair_samples = {stamp: {} for stamp in stamps}
    buffer = Buffer(cache_time=Duration(seconds=120))
    for topic, message in messages(capture / "raw", (*topic_stamps, "/tf", "/tf_static")):
        if topic in ("/tf", "/tf_static"):
            insert = buffer.set_transform_static if topic == "/tf_static" else buffer.set_transform
            for transform in message.transforms:
                insert(transform, "recorded")
            continue
        stamp = time_ns(message)
        topic_stamps[topic].add(stamp)
        if stamp in pair_samples:
            pair_samples[stamp][topic] = message
    return pair_samples, topic_stamps, buffer


def verify(trial, delivery_dir):
    capture = trial / "capture"
    world = capture / "unfamiliar-world.sdf"
    replay = capture / "replay.json"
    frames = load(replay)["frames"]
    index = next(i for i, frame in enumerate(frames) if frame.get("obstruction"))
    samples = frames[index - 1:index + 1]
    assert len(samples) == 2 and not samples[0]["obstruction"]
    detected = samples[-1]
    observation = detected["obstruction"]
    first = observation["first"]
    stamps = [frame["stampMs"] * 1_000_000 for frame in samples]
    pair_samples, topic_stamps, buffer = raw_inputs(capture, stamps)
    simultaneous = sorted(set.intersection(*topic_stamps.values()))
    inside = [stamp for stamp in simultaneous
              if frames[0]["stampMs"] * 1_000_000 <= stamp <= frames[-1]["stampMs"] * 1_000_000]
    gaps = np.diff(inside) / 1_000_000
    cadence = {
        "simultaneous_samples": len(inside), "first_ns": inside[0], "last_ns": inside[-1],
        "mean_hz": round(1000 / float(np.mean(gaps)), 3), "max_gap_ms": float(np.max(gaps)),
        "median_gap_ms": float(np.median(gaps)),
    }
    mount_nodes = ElementTree.parse(world).findall("./world/model[@name='rbw_rig']/link/sensor")
    mounts = {sensor.get("name"): tuple(map(float, sensor.findtext("pose").split())) for sensor in mount_nodes}
    calibrated_frames = []
    camera_results = {}

    for frame, stamp in zip(samples, stamps):
        pair = pair_samples[stamp]
        at = Time(nanoseconds=stamp)
        tf = buffer.lookup_transform(MAP, pair[LIDAR].header.frame_id, at)
        assert registered_cloud(pair[LIDAR], tf.transform, MAP) == frame["cloud"]
        views = []
        for name in CAMERAS:
            image, info = pair[RGB[name]], pair[INFO[name]]
            optical_frame = image.header.frame_id
            map_to_optical = buffer.lookup_transform(optical_frame, MAP, at)
            optical_to_base = buffer.lookup_transform(BASE, optical_frame, at)
            view = calibrated_view(image, info, map_to_optical.transform)
            assert view and time_ns(image) == time_ns(info) == time_ns(pair[LIDAR]) == stamp
            origin, forward = transform_points(np.asarray([[0, 0, 0], [0, 0, 1]]), optical_to_base.transform)
            assert np.allclose(origin, mounts[name][:3], atol=1e-6)
            yaw = mounts[name][5]
            assert np.allclose(forward - origin, [cos(yaw), sin(yaw), 0], atol=1e-6)
            views.append(view)
            received = set.intersection(topic_stamps[RGB[name]], topic_stamps[INFO[name]], topic_stamps[LIDAR])
            assert len(received) >= 60 and min(received) < stamp < max(received)
            assert next(item for item in frame["sensors"] if item["id"] == f"camera-{name}")["status"] == "fresh"
            camera_results[name] = {
                "frame": optical_frame, "image_topic": RGB[name], "calibration_topic": INFO[name],
                "paired_frames": len(received), "first_ns": min(received), "last_ns": max(received),
                "mount_m": origin.tolist(), "yaw_rad": yaw, "intrinsics": list(info.k),
            }
        calibrated_frames.append(views)

    def recompute(filter_views):
        front, intrinsics, _ = calibrated_frames[0][0]
        tracker = ObstructionFixture(intrinsics, front["frame"], world)
        for prior in frames[:index - 1]:
            tracker.observe(prior, [])
        results = [tracker.observe({**frame}, filter_views(views)) for frame, views in zip(samples, calibrated_frames)]
        assert results[0] is None
        return results[1]

    measured = recompute(lambda views: views)
    assert measured == observation
    selected = first["cameraFrame"]
    assert selected == camera_results["left"]["frame"]
    assert recompute(lambda views: [view for view in views if view[0]["frame"] != selected]) is None
    assert recompute(lambda views: [({**camera, "stampMs": camera["stampMs"] - 1}, k, tf)
                                    for camera, k, tf in views]) is None
    jpeg = base64.b64decode(next(camera["jpeg"] for camera, _, _ in calibrated_frames[-1] if camera["frame"] == selected))
    assert jpeg == base64.b64decode(detected["camera"]["jpeg"])
    assert sha256(jpeg).hexdigest() == first["imageSha256"]
    truth = load(capture / "fixture-truth.json")["poses"]
    reference = min(truth, key=lambda pose: abs(pose["stampMs"] - first["stampMs"]))
    skew = abs(reference["stampMs"] - first["stampMs"])
    distance = hypot(first["centerM"][0] - reference["crossing"][0], first["centerM"][1] - reference["crossing"][1])
    assert skew <= 45 and distance <= 0.34

    delivery = load(delivery_dir / "jetson-fleet-verified.json")
    incident = delivery["incident"]
    fleet = load(delivery_dir / "fleet-receipt.json")
    voice = load(delivery_dir / "voice/voice-receipt.json")
    if delivery["replay_pacing"].get("live_domain") is not None:
        assert len(inside) == len(frames) and np.all(gaps == 200)
        submitted = delivery["speech"]["output"]["evidence_at_submission"]
        active = next(frame for frame in frames if frame["sequence"] == submitted["sequence"])
        assert active["obstruction"]["first"] == first
        assert submitted["paired_stamp_ms"] == active["stampMs"] > first["stampMs"]
        assert submitted["sequence"] > voice["first_frame"] and 0 <= submitted["age_ms"] <= 1000
    assert fleet["incident"] == incident and voice["deliveries"] == [{**incident, "delivery": "simulated-live"}]
    assert incident["incident_id"] == f'{detected["session"]}:unfamiliar-obstruction:{observation["eventId"]}'
    assert incident["observation"]["trackId"] == observation["trackId"]
    for sequence in (fleet["sequence"], voice["first_frame"], fleet["reconnectSequence"]):
        source = next(frame for frame in frames if frame["sequence"] == sequence)
        assert source["obstruction"]["first"] == first
    assert fleet["reconnectSequence"] > fleet["sequence"]
    assert voice["speech"][0]["output"] == delivery["speech"]["output"]
    wav = delivery_dir / "voice" / delivery["speech"]["output"]["rendered_wav"]
    assert digest(wav) == delivery["file_loopback"]["wav_sha256"]
    assert incident["observation"]["cameraFrame"] == selected and incident["observation"]["first"] == first
    assert incident["observation"]["identity"] == "unknown"
    assert incident["provenance"]["fixtureSha256"] == digest(world)
    assert incident["provenance"]["session"] == detected["session"]
    assert delivery["speech"]["incident_id"] == incident["incident_id"] and delivery["speech"]["text"] == incident["text"]
    assert delivery["capture_sha256"] == digest(replay)
    assert delivery["fleet_methods"] == ["GET"] and delivery["fleet_one_alert"] and delivery["fleet_cleared"]
    assert delivery["playback_submissions"] == 1 and delivery["motion_requests"] == 0
    assert delivery["speech"]["output"]["sink"] == "alsa-null"
    assert delivery["speech"]["output"]["wav_sha256"] == delivery["file_loopback"]["wav_sha256"]
    displacement = max(hypot(frame["pose"]["x"] - 0.55, frame["pose"]["y"]) for frame in frames)
    assert displacement < 0.01
    assert {frame["obstruction"]["eventId"] for frame in frames if frame["obstruction"]} == {observation["eventId"]}

    (trial / "first-camera-frame.jpg").write_bytes(jpeg)
    return {
        "session": detected["session"], "replay_frames": len(frames), "raw_pair_ns": stamps[-1],
        "camera_info_image_lidar_cadence": cadence,
        "confirmation_pair_ns": stamps, "cameras": camera_results, "selected_camera": selected,
        "lidar_frame": pair_samples[stamps[-1]][LIDAR].header.frame_id, "support_points": measured["support"],
        "range_m": first["rangeM"], "ground_truth_skew_ms": skew, "surface_to_prop_center_m": round(distance, 3),
        "missing_left_suppressed": True, "stale_pairs_suppressed": True, "rig_displacement_m": displacement,
        "bag_sha256": {path.name: digest(path) for path in sorted((capture / "raw").glob("*.mcap"))},
        "image_sha256": first["imageSha256"], "world_sha256": digest(world), "delivery": delivery,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("delivery", type=Path)
    args = parser.parse_args()
    evidence = json.dumps(verify(args.trial, args.delivery), indent=2) + "\n"
    (args.trial / "source-verification.json").write_text(evidence, encoding="utf-8")
    print(evidence, end="")
