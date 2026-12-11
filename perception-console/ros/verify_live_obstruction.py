"""Recompute the live obstruction evidence from the original capture and delivery receipts."""

import argparse
import base64
import hashlib
import json
from math import hypot
from pathlib import Path

from rclpy.duration import Duration
from rclpy.time import Time
from tf2_ros import Buffer

from export_slam_replay import messages, time_ns
from obstruction_fixture import ObstructionFixture
from stream_ros import camera_preview, registered_cloud


RGB = "/rbw/doorway/front"
LIDAR = "/rbw/doorway/lidar/points"
INFO = "/rbw/doorway/info"


def read_json(path):
    return json.loads(path.read_bytes())


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verify(trial):
    capture = trial / "capture"
    world = capture / "unfamiliar-world.sdf"
    frames = read_json(capture / "replay.json")["frames"]
    truth = read_json(capture / "fixture-truth.json")
    browser = read_json(trial / "fleet-receipt.json")
    voice = read_json(trial / "voice/voice-receipt.json")
    incident = browser["incident"]
    say, = voice["speech"]
    assert voice["deliveries"] == [{**incident, "delivery": "simulated-live"}]
    assert say["incident_id"] == incident["incident_id"] and say["text"] == incident["text"]
    assert browser["oneAlert"] and browser["cleared"]
    assert browser["reconnectSequence"] > browser["sequence"] and browser["methods"] == ["GET"]
    assert voice["repeats_suppressed"] > 0 and voice["evidence_cleared"] and voice["motion_requests"] == 0
    wav = trial / "voice" / say["output"]["rendered_wav"]
    assert sha256(wav.read_bytes()) == say["output"]["wav_sha256"]

    assert incident["provenance"]["fixtureSha256"] == sha256(world.read_bytes())
    assert incident["observation"]["identity"] == "unknown"
    first = incident["observation"]["first"]
    frame, = (item for item in frames if item["stampMs"] == first["stampMs"])
    for sequence in (browser["sequence"], voice["first_frame"], browser["reconnectSequence"]):
        delivered, = (item for item in frames if item["sequence"] == sequence)
        assert delivered["obstruction"]["first"] == first
    exact_ns = first["stampMs"] * 1_000_000
    buffer = Buffer(cache_time=Duration(seconds=120))
    pair = {}
    for topic, message in messages(capture / "raw", (RGB, LIDAR, INFO, "/tf", "/tf_static")):
        if topic in ("/tf", "/tf_static"):
            for transform in message.transforms:
                if topic == "/tf_static":
                    buffer.set_transform_static(transform, "recorded")
                else:
                    buffer.set_transform(transform, "recorded")
        elif time_ns(message) == exact_ns:
            pair[topic] = message
    assert {RGB, LIDAR, INFO} <= pair.keys()
    assert pair[RGB].header.frame_id == pair[INFO].header.frame_id == frame["camera"]["frame"]
    assert list(pair[INFO].k) == truth["cameraK"]
    jpeg = base64.b64decode(camera_preview(pair[RGB])["jpeg"])
    assert jpeg == base64.b64decode(frame["camera"]["jpeg"]) and sha256(jpeg) == first["imageSha256"]
    lidar_tf = buffer.lookup_transform(frame["frame"], pair[LIDAR].header.frame_id,
                                       Time(nanoseconds=exact_ns)).transform
    assert registered_cloud(pair[LIDAR], lidar_tf, frame["frame"]) == frame["cloud"]

    tracker = ObstructionFixture(truth["cameraK"], frame["camera"]["frame"], world)
    for sample in frames[:frames.index(frame) + 1]:
        assert tracker.observe(sample) == sample["obstruction"]
    assert frame["obstruction"]["first"] == first
    pose_ref = min(truth["poses"], key=lambda item: abs(item["stampMs"] - first["stampMs"]))
    dt = abs(pose_ref["stampMs"] - first["stampMs"])
    x, y, _ = first["centerM"]
    gx, gy = pose_ref["crossing"]
    distance_to_truth = hypot(x - gx, y - gy)
    assert dt <= 45 and distance_to_truth <= 0.34
    (trial / "first-camera-frame.jpg").write_bytes(jpeg)
    return dict(incident_id=incident["incident_id"], text=incident["text"], full_payload_match=True,
                raw_camera_ns=time_ns(pair[RGB]), raw_lidar_ns=time_ns(pair[LIDAR]),
                raw_camera_frame=pair[RGB].header.frame_id, raw_lidar_frame=pair[LIDAR].header.frame_id,
                replay_frames=len(frames), support=frame["obstruction"]["support"], range_m=first["rangeM"],
                ground_truth_skew_ms=dt, surface_to_prop_center_m=round(distance_to_truth, 3),
                world_sha256=sha256(world.read_bytes()), image_sha256=sha256(jpeg),
                wav_sha256=say["output"]["wav_sha256"], repeats_suppressed=voice["repeats_suppressed"],
                native_playback=say["output"].get("backend"), motion_requests=voice["motion_requests"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    evidence = json.dumps(verify(args.trial), indent=2) + "\n"
    (args.trial / "source-verification.json").write_text(evidence, encoding="utf-8")
    print(evidence, end="")
