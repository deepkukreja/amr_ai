"""Separate fixture segmentation from the general mask-to-map geometry."""

import cv2
import numpy as np
from rclpy.time import Time
from tf2_ros import TransformException

from depth_preview import depth_array
from mask_geometry import measured_mask_point
from stream_ros import transform_points


def jacket_mask(rgb):
    red, green, blue = rgb.astype(np.float32).transpose(2, 0, 1)
    orange = (red > 95) & (red > 1.30 * green) & (green > 1.30 * blue)
    _, labels, components, _ = cv2.connectedComponentsWithStats(orange.astype(np.uint8), connectivity=8)
    if len(components) < 2:
        return None
    largest = 1 + int(np.argmax(components[1:, cv2.CC_STAT_AREA]))
    return labels == largest if components[largest, cv2.CC_STAT_AREA] >= 60 else None


def registered_pixels(buffer, at, rgb_info, depth_info, shape):
    if rgb_info is None or depth_info is None or not all(
        (item.height, item.width) == shape and item.binning_x <= 1 and item.binning_y <= 1
        and not item.roi.width and not item.roi.height and np.allclose(item.d, 0)
        for item in (rgb_info, depth_info)
    ) or not np.allclose(rgb_info.k, depth_info.k, atol=1e-4):
        return False
    if rgb_info.header.frame_id == depth_info.header.frame_id:
        return True
    try:
        relative = buffer.lookup_transform(depth_info.header.frame_id, rgb_info.header.frame_id,
                                           Time(nanoseconds=at)).transform
    except TransformException:
        return False
    p, q = relative.translation, relative.rotation
    return np.allclose([p.x, p.y, p.z, q.x, q.y, q.z, abs(q.w)], [0, 0, 0, 0, 0, 0, 1], atol=1e-5)


def anchor_from_mask(mask, image, calibration, extrinsic, frame, stamp):
    v, u = np.nonzero(mask)
    height, width = mask.shape
    bbox = [u.min() / width, v.min() / height, (u.max() + 1) / width, (v.max() + 1) / height]
    result = {"stampMs": stamp, "box": bbox, "anchor": None}
    if image is None or extrinsic is None:
        return result
    depth = depth_array(image)
    if depth is None or depth.shape != mask.shape:
        return result
    depth = depth.astype(float) * (1000 if image.encoding == "32FC1" else 1)
    point = measured_mask_point(np.where(depth <= 30000, depth, 0), mask, np.asarray(calibration.k).reshape(3, 3))
    if point is not None:
        position = transform_points(point, extrinsic)
        if np.isfinite(position).all():
            result["anchor"] = {"stampMs": stamp, "frame": frame, "sourceFrame": image.header.frame_id,
                                "position": position.round(4).tolist(), "rangeM": round(float(point[2]), 4)}
    return result
