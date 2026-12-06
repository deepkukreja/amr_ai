"""Read-only obstruction association for a calibrated, flat-ground replay."""

from dataclasses import dataclass
from math import cos, sin

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree


PATH_RADIUS_M = 0.45
TRACK_GAP_MS = 600
NEIGHBOR_M = 0.19


@dataclass
class Group:
    points: np.ndarray
    center: np.ndarray
    stamp: int
    track_id: int | None = None

    def as_record(self):
        return {
            "track_id": self.track_id,
            "center_m": self.center.round(3).tolist(),
            "bounds_m": [self.points.min(axis=0).round(3).tolist(),
                         self.points.max(axis=0).round(3).tolist()],
            "support": len(self.points),
        }


@dataclass
class Event:
    event_id: int
    path: np.ndarray
    path_stamp: int
    track_ids: set
    last_observed: int


def group_returns(points, stamp):
    if len(points) < 3:
        return []
    links = cKDTree(points[:, :2]).query_pairs(NEIGHBOR_M, output_type="ndarray")
    adjacency = coo_matrix((np.ones(len(links), dtype=bool), links.T), shape=(len(points),) * 2)
    count, labels = connected_components(adjacency, directed=False)
    groups = []
    for label in range(count):
        surface = points[labels == label]
        if len(surface) >= 3:
            groups.append(Group(surface, np.median(surface, axis=0), stamp))
    return groups


def crosses_path(group, path):
    starts = path[:-1]
    segments = path[1:] - starts
    offsets = group.points[:, None, :2] - starts
    squared_length = np.sum(segments ** 2, axis=1)
    projection = np.sum(offsets * segments, axis=2) / np.maximum(squared_length, 1e-12)
    delta = offsets - np.clip(projection, 0.0, 1.0)[..., None] * segments
    near = np.any(np.sum(delta ** 2, axis=2) <= PATH_RADIUS_M ** 2, axis=1)
    return np.count_nonzero(near) >= 2


def eligible_returns(cloud, pose):
    points = np.asarray(cloud["points"], dtype=float).reshape((-1, 3))
    dx, dy = (points[:, :2] - [pose["x"], pose["y"]]).T
    forward = dx * cos(pose["yaw"]) + dy * sin(pose["yaw"])
    z = points[:, 2]
    valid = np.isfinite(points).all(axis=1) & (z >= 0.18) & (z <= 1.65)
    valid &= (forward > 0.10) & (dx ** 2 + dy ** 2 <= 5.0 ** 2)
    return points[valid]


def fresh_path(frame):
    plan = frame["plan"]
    if not plan or plan["frame"] != frame["frame"] or not 0 <= frame["stampMs"] - plan["stampMs"] <= 200:
        return None
    points = np.asarray(plan["points"], dtype=float)
    if points.ndim != 2 or points.shape[0] < 2 or points.shape[1] < 2 or not np.isfinite(points).all():
        return None
    return points[:, :2]


def project(points, pose, k, offset):
    dx, dy = (points[:, :2] - [pose["x"], pose["y"]]).T
    local_x = dx * cos(pose["yaw"]) + dy * sin(pose["yaw"])
    local_y = -dx * sin(pose["yaw"]) + dy * cos(pose["yaw"])
    optical = np.column_stack((offset[1] - local_y, offset[2] - points[:, 2], local_x - offset[0]))
    visible = optical[:, 2] > 0.08
    optical = optical[visible]
    pixels = (optical @ k.T)[:, :2] / optical[:, 2:]
    return pixels, optical[:, 2]


class ObstructionReplay:
    def __init__(self, intrinsics, camera_frame, camera_offset):
        self.k = np.asarray(intrinsics, dtype=float)
        if (self.k.shape != (3, 3) or not np.isfinite(self.k).all()
                or min(self.k[0, 0], self.k[1, 1]) <= 0 or not np.allclose(self.k[2], [0, 0, 1])):
            raise ValueError("Expected valid camera intrinsics")
        self.camera_frame = camera_frame
        self.camera_offset = camera_offset
        self.identity = None
        self.stamp = None
        self.tracks = {}
        self.next_track_id = 1
        self.event = None
        self.next_event_id = 1

    def associate(self, groups, stamp):
        # Keep a short history through dropouts. Assign only mutual unique matches.
        self.tracks = {key: old for key, old in self.tracks.items()
                       if stamp - old.stamp <= TRACK_GAP_MS}
        matches = [
            [key for key, old in self.tracks.items()
             if np.linalg.norm(group.center[:2] - old.center[:2]) <= 0.12 + 0.0014 * (stamp - old.stamp)]
            for group in groups
        ]
        counts = {}
        for choices in matches:
            for key in choices:
                counts[key] = counts.get(key, 0) + 1
        for group, choices in zip(groups, matches):
            if not choices:
                group.track_id = self.next_track_id
                self.next_track_id += 1
            elif len(choices) == 1 and counts[choices[0]] == 1:
                group.track_id = choices[0]
            if group.track_id is not None:
                self.tracks[group.track_id] = group

    def camera_projection(self, frame, group, returns):
        camera = frame["camera"]
        # The replay pose belongs to this exact acquisition. An earlier image
        # requires its own pose and calibration, so there is no fallback to it.
        if not camera or camera["frame"] != self.camera_frame or camera["stampMs"] != self.stamp:
            return {"state": "unavailable"}
        width, height = camera["width"], camera["height"]
        pixels, depths = project(group.points, frame["pose"], self.k, self.camera_offset)
        visible = (pixels >= 0).all(axis=1) & (pixels < [width, height]).all(axis=1)
        pixel_depths, range_depths = project(returns, frame["pose"], self.k, self.camera_offset)
        nearest_depth = {}
        for px, depth in zip(pixel_depths, range_depths):
            cell = tuple((px // 4).astype(int))
            nearest_depth[cell] = min(depth, nearest_depth.get(cell, np.inf))
        supported = [px for px, depth in zip(pixels[visible], depths[visible])
                     if depth <= nearest_depth.get(tuple((px // 4).astype(int)), np.inf) + 0.15]
        if len(supported) < 3:
            return {"state": "insufficient_support"}
        low = np.floor(np.min(supported, axis=0)).astype(int)
        high = np.minimum(np.ceil(np.max(supported, axis=0)).astype(int) + 1, [width, height])
        return {
            "state": "projected", "frame": camera["frame"], "stamp_ms": self.stamp,
            "bounds_px": [*low.tolist(), *high.tolist()], "support": len(supported),
            "pixels": np.asarray(supported).round(2).tolist(),
        }

    def result(self, state, groups=(), camera=None):
        event = self.event
        return {
            "stamp_ms": self.stamp,
            "state": state,
            "event_id": event.event_id if event else None,
            "path_stamp_ms": event.path_stamp if event else None,
            "track_ids": [group.track_id for group in groups if group.track_id is not None],
            "candidates": [group.as_record() for group in groups],
            "camera": camera if camera is not None else {"state": state},
        }

    def observe(self, frame):
        identity = frame["session"], frame["clock"], frame["frame"]
        stamp = frame["stampMs"]
        if self.identity is not None and (identity != self.identity or stamp <= self.stamp):
            raise ValueError("Replay identity changed or acquisition order is invalid")
        self.identity, self.stamp = identity, stamp
        if self.event and stamp - self.event.last_observed > TRACK_GAP_MS:
            self.event = None
        cloud, pose = frame["cloud"], frame["pose"]
        if not cloud or not pose or cloud["frame"] != frame["frame"] or cloud["stampMs"] != stamp or pose["stampMs"] != stamp:
            return self.result("unavailable")
        returns = eligible_returns(cloud, pose)
        groups = group_returns(returns, stamp)
        self.associate(groups, stamp)

        path = self.event.path if self.event else fresh_path(frame)
        if path is None:
            return self.result("unavailable")
        blocking = [group for group in groups if crosses_path(group, path)]
        if not blocking:
            return self.result("unavailable" if self.event else "not_observed")
        track_ids = {group.track_id for group in blocking if group.track_id is not None}
        if self.event is None:
            self.event = Event(self.next_event_id, path, frame["plan"]["stampMs"], track_ids, stamp)
            self.next_event_id += 1
        elif self.event.track_ids & track_ids:
            self.event.last_observed = stamp
        elif all(group.track_id is not None for group in blocking):
            return self.result("unavailable")
        if len(blocking) != 1 or blocking[0].track_id is None:
            return self.result("ambiguous", blocking)
        return self.result("matched", blocking, self.camera_projection(frame, blocking[0], returns))
