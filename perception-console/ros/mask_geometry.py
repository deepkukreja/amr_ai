"""Geometry for depth supported by a foreground mask."""

import cv2
import numpy as np


def mask_support(depth, mask, *, erode=False):
    if depth.shape != mask.shape:
        raise ValueError("Depth and mask geometry differ")
    if erode:
        mask = cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8),
                         borderType=cv2.BORDER_CONSTANT, borderValue=0).astype(bool)
    valid = mask & np.isfinite(depth) & (depth > 50)
    if valid.sum() < max(20, 0.10 * int(mask.sum())):
        return None
    return valid


def measured_mask_point(depth_mm, mask, intrinsics, offset=(0, 0)):
    """Return one measured optical point near the foreground median, in metres."""
    valid = mask_support(depth_mm, mask, erode=True)
    if valid is None:
        return None
    v, u = np.nonzero(valid)
    samples = depth_mm[v, u]
    pixel_distance = (v - np.median(v)) ** 2 + (u - np.median(u)) ** 2
    chosen = np.lexsort((pixel_distance, np.abs(samples - np.median(samples))))[0]
    ray = [u[chosen] + offset[0], v[chosen] + offset[1], 1]
    try:
        point = np.linalg.solve(intrinsics, ray) * (float(samples[chosen]) * 0.001)
    except np.linalg.LinAlgError:
        return None
    return point if np.isfinite(point).all() else None
