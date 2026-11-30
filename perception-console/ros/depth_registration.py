"""Unproject bounded samples of calibrated optical-axis depth."""

import math

import numpy as np

from depth_preview import depth_array


MAX_MAP_DEPTH_POINTS = 1024
MAX_LIDAR_SKEW_MS = 100


def optical_points(message, info):
    if ((info.width, info.height) != (message.width, message.height)
            or info.binning_x > 1 or info.binning_y > 1 or info.roi.width or info.roi.height
            or not np.allclose(info.d, 0, atol=1e-9)):
        return None
    matrix = np.asarray(info.k).reshape(3, 3)
    if (not np.isfinite(matrix).all() or min(matrix[0, 0], matrix[1, 1]) <= 0
            or not np.allclose(matrix[2], [0, 0, 1])):
        return None
    image = depth_array(message)
    if image is None:
        return None
    height, width = image.shape
    stride = max(1, math.ceil(math.sqrt(image.size / MAX_MAP_DEPTH_POINTS)))
    while math.ceil(height / stride) * math.ceil(width / stride) > MAX_MAP_DEPTH_POINTS:
        stride += 1
    v, u = np.mgrid[:height:stride, :width:stride]
    z = image[::stride, ::stride].astype(float)
    if message.encoding == "16UC1":
        z *= 0.001
    keep = np.isfinite(z) & (z > 0) & (z <= 30)
    if not keep.any():
        return None
    pixels = np.stack((u[keep], v[keep], np.ones(keep.sum())))
    try:
        return np.linalg.solve(matrix, pixels).T * z[keep, None]
    except np.linalg.LinAlgError:
        return None
