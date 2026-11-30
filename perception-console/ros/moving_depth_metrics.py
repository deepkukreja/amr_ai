"""Ground-truth timing and fixed-landmark checks for the moving simulator run."""

from bisect import bisect_left
import math

import numpy as np


def interpolate_truth(samples, stamp):
    """Return planar position, heading and speeds at a bracketed acquisition stamp."""
    index = bisect_left(samples, stamp, key=lambda sample: sample[0])
    if index < len(samples) and samples[index][0] == stamp:
        return samples[index][1:]
    if not 0 < index < len(samples):
        return None
    before, after = samples[index - 1], samples[index]
    gap = after[0] - before[0]
    if not 0 < gap <= 100_000_000:
        return None
    fraction = (stamp - before[0]) / gap
    yaw_delta = math.remainder(after[3] - before[3], 2 * math.pi)
    x, y, _, speed, turn = [a + fraction * (b - a) for a, b in zip(before[1:], after[1:])]
    return x, y, math.remainder(before[3] + fraction * yaw_delta, 2 * math.pi), speed, turn


def map_to_world(points, map_pose, world_pose):
    """Use one stationary anchor to compare map points with Gazebo geometry."""
    dx, dy = (points[:, :2] - map_pose[:2]).T
    angle = world_pose[2] - map_pose[2]
    cosine, sine = math.cos(angle), math.sin(angle)
    x = world_pose[0] + cosine * dx - sine * dy
    y = world_pose[1] + sine * dx + cosine * dy
    return np.column_stack((x, y, points[:, 2]))


def wall_offsets(points, plane):
    wall_x, min_y, max_y, min_z, max_z = plane
    x, y, z = points.T
    offset = x - wall_x
    return offset[(abs(offset) <= .25) & (y >= min_y) & (y <= max_y) & (z >= min_z) & (z <= max_z)]
