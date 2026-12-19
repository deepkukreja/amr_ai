"""Class-free observation for the calibrated Gazebo doorway rig."""

import base64
from copy import deepcopy
import hashlib
from math import hypot
from pathlib import Path
import sys
from xml.etree import ElementTree

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from obstruction_tracks import ObstructionReplay


class ObstructionFixture:
    def __init__(self, intrinsics, camera_frame, world):
        self.tracker = ObstructionReplay(np.asarray(intrinsics).reshape(3, 3), camera_frame, (0.25, 0, 0.92))
        self.fixture_sha256 = hashlib.sha256(world.read_bytes()).hexdigest()
        self.previous = None
        self.active = None
        self.first = None

    def observe(self, frame, views=None, *, include_range=False):
        result = self.tracker.observe(frame, views)
        projection = result["camera"]
        if result["state"] != "matched" or projection["state"] != "projected":
            self.previous = None
            return None
        group = result["candidates"][0]
        identity = result["event_id"], group["track_id"]
        consecutive = identity == self.previous
        self.previous = identity
        if not consecutive:
            return None
        if views is not None:
            frame["camera"] = next(camera for camera, _, _ in views if camera["frame"] == projection["frame"])
        camera = frame["camera"]
        if self.active != identity:
            self.active = identity
            center = group["center_m"]
            pose = frame["pose"]
            image_bytes = base64.b64decode(camera["jpeg"])
            image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
            pixels = np.clip(np.asarray(projection["pixels"], dtype=int), 0, [image.shape[1] - 1, image.shape[0] - 1])
            blue, green, red = image[pixels[:, 1], pixels[:, 0]].astype(float).T
            turquoise = (blue > 65) & (green > 65) & (blue > 1.4 * red) & (green > 1.4 * red)
            self.first = {
                "stampMs": camera["stampMs"], "centerM": center,
                "rangeM": round(hypot(center[0] - pose["x"], center[1] - pose["y"]), 3),
                "color": "turquoise" if np.mean(turquoise) >= 0.6 else None,
                "imageSha256": hashlib.sha256(image_bytes).hexdigest(),
            }
            if views is not None:
                self.first["cameraFrame"] = camera["frame"]
        width, height = camera["width"], camera["height"]
        bounds = [number / limit for number, limit in zip(projection["bounds_px"], (width, height, width, height))]
        position, base = group["center_m"], frame["pose"]
        return {
            **({"observedRangeM": round(hypot(position[0]-base["x"], position[1]-base["y"]), 3)}
               if include_range else {}),
            "eventId": identity[0], "trackId": identity[1], "fixtureSha256": self.fixture_sha256,
            "cameraFrame": camera["frame"], "cameraStampMs": camera["stampMs"],
            "lidarStampMs": frame["cloud"]["stampMs"],
            "support": projection["support"], "bounds": bounds, "first": self.first,
        }


def prepare_world(source, destination, surround=False):
    world = ElementTree.parse(source)
    body = world.find("./world/model[@name='rbw_crossing']/link")
    for visual in body.findall("visual"):
        body.remove(visual)
    body.append(ElementTree.fromstring("""<visual name="cylinder"><pose>0 0 .72 0 0 0</pose>
      <geometry><cylinder><radius>.29</radius><length>1.15</length></cylinder></geometry>
      <material><ambient>0.03 0.72 0.75 1</ambient><diffuse>0.03 0.72 0.75 1</diffuse></material></visual>"""))
    body.append(ElementTree.fromstring("""<visual name="offset_cap"><pose>0 .07 1.34 0 0 .45</pose>
      <geometry><box><size>.28 .44 .19</size></box></geometry>
      <material><ambient>0.03 0.72 0.75 1</ambient><diffuse>0.03 0.72 0.75 1</diffuse></material></visual>"""))
    if surround:
        rig = world.find("./world/model[@name='rbw_rig']")
        rig.find("pose").text = "0.55 0 0 0 0 0"
        link = rig.find("link")
        front = link.find("sensor[@name='front']")
        for name, pose in {
            "left": "0 0.24 0.92 0 0 1.5707963267948966",
            "right": "0 -0.24 0.92 0 0 -1.5707963267948966",
            "rear": "-0.25 0 0.92 0 0 3.141592653589793",
        }.items():
            sensor = deepcopy(front)
            sensor.set("name", name)
            sensor.find("pose").text = pose
            sensor.find("topic").text = f"/rbw/doorway/{name}"
            sensor.find("camera/camera_info_topic").text = f"/rbw/doorway/{name}/info"
            link.append(sensor)
        world.find("./world/model[@name='rbw_crossing']/pose").text = "4.4 1.9 0 0 0 0"
    world.write(destination, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--surround", action="store_true")
    args = parser.parse_args()
    prepare_world(args.source, args.destination, args.surround)
