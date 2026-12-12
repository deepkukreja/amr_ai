"""Calibrate an exact simulated camera and LiDAR acquisition using ROS headers and TF."""

from collections import deque

import numpy as np
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image

from stream_ros import camera_preview, milliseconds, transform_points


ADDITIONAL_CAMERAS = ("left", "right", "rear")


def calibrated_view(image, info, map_to_optical):
    if (image.header != info.header or (image.width, image.height) != (info.width, info.height)
            or any(info.d) or info.binning_x > 1 or info.binning_y > 1 or info.roi.width or info.roi.height
            or not image.header.frame_id or map_to_optical is None):
        return None
    intrinsics = np.asarray(info.k).reshape(3, 3)
    if (not np.isfinite(intrinsics).all() or min(intrinsics[0, 0], intrinsics[1, 1]) <= 0
            or not np.allclose(intrinsics[2], [0, 0, 1])):
        return None
    preview = camera_preview(image)
    if preview is None:
        return None
    scale = [preview["width"] / info.width, preview["height"] / info.height, 1]
    return preview, intrinsics * np.asarray(scale)[:, None], lambda points: transform_points(points, map_to_optical)


class SurroundCameras:
    def __init__(self, reader, topics):
        self.reader = reader
        self.images = {"front": reader.images}
        self.infos = {"front": reader.calibrations}
        for name in ADDITIONAL_CAMERAS:
            self.images[name], self.infos[name] = deque(maxlen=5), deque(maxlen=5)
            reader.create_subscription(Image, f"{topics}/{name}", reader.cache(self.images[name]), qos_profile_sensor_data)
            reader.create_subscription(CameraInfo, f"{topics}/{name}/info", reader.cache(self.infos[name]), qos_profile_sensor_data)

    def views(self, cloud_header, map_frame):
        stamp = cloud_header.stamp
        views, health = [], []
        for name, images in self.images.items():
            image = next((item for _, item in reversed(images) if item.header.stamp == stamp), None)
            info = next((item for _, item in reversed(self.infos[name]) if image and item.header == image.header), None)
            view = None
            if info:
                transform = self.reader.get_tf(image.header.frame_id, map_frame, Time.from_msg(stamp))
                if transform:
                    view = calibrated_view(image, info, transform.transform)
            if view:
                views.append(view)
            health.append({"id": f"camera-{name}", "name": f"{name.title()} camera",
                           "status": "fresh" if view else "unregistered" if image else "unavailable",
                           "frame": image.header.frame_id if image else None,
                           "stampMs": milliseconds(stamp) if image else None, "ageMs": 0 if image else None})
        return views, health
