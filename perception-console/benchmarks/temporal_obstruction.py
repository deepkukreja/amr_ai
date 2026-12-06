"""Require fresh, consistent evidence before displaying a replay marker."""

import numpy as np


MIN_POINTS = 12
DEPTH_TOLERANCE_M = 0.12
CONFIRMATION_SAMPLES = 3


class MarkerConfirmation:
    """Track display evidence using one replay's acquisition clock."""

    def __init__(self, max_gap):
        self.max_gap = max_gap
        self.last_sample = None
        self.last_stamp = None
        self.key = None
        self.streak = 0

    def observe(self, sample, stamp, key, evidence):
        if self.last_sample is not None and (sample <= self.last_sample or stamp <= self.last_stamp):
            raise ValueError("Marker observations must advance by sample and acquisition stamp")
        consecutive = (self.last_sample is not None and sample == self.last_sample + 1
                       and stamp - self.last_stamp <= self.max_gap)
        self.last_sample, self.last_stamp = sample, stamp

        state = evidence["state"]
        if state != "measured" or key is None:
            self.key, self.streak = None, 0
            return {"state": state if state != "measured" else "missing_identity", "streak": 0}
        self.streak = self.streak + 1 if consecutive and key == self.key else 1
        self.key = key
        if self.streak < CONFIRMATION_SAMPLES:
            return {"state": "tentative", "streak": self.streak}
        return {"state": "confirmed", "streak": self.streak, "pixels": evidence["pixels"]}


def confirm_projection(gate, sample, source, row):
    camera = row["camera"]
    key = (source, row["event_id"], *row["track_ids"], camera.get("frame"))
    evidence = ({"state": "measured", "pixels": camera["pixels"]}
                if camera["state"] == "projected" else {"state": camera["state"]})
    return gate.observe(sample, row["stamp_ms"], key, evidence)


def make_surface_patch(depth_mm, pose, k, seed):
    """Lift a small registered depth patch into the dataset world frame."""
    x, y = seed
    height, width = depth_mm.shape
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Surface seed lies outside the depth image")
    central = depth_mm[max(0, y - 4):y + 5, max(0, x - 4):x + 5]
    valid = central[central > 50]
    if valid.size < 20:
        raise ValueError("Surface seed has insufficient measured depth")
    anchor_z = np.median(valid) * 0.001
    v, u = np.mgrid[max(0, y - 24):min(height, y + 25):3, max(0, x - 24):min(width, x + 25):3]
    z = depth_mm[v, u] * 0.001
    supported = (z > 0.05) & (np.abs(z - anchor_z) <= DEPTH_TOLERANCE_M)
    if np.count_nonzero(supported) < MIN_POINTS:
        raise ValueError("Surface patch has insufficient measured points")
    homogeneous = np.column_stack((u[supported], v[supported], np.ones(np.count_nonzero(supported))))
    optical = np.linalg.solve(k, homogeneous.T).T * z[supported, None]
    return optical @ pose[:3, :3].T + pose[:3, 3]


def project_surface(world_points, pose, k, image_size):
    """Project the reference patch, retaining one nearest depth per image pixel."""
    optical = (world_points - pose[:3, 3]) @ pose[:3, :3]
    optical = optical[optical[:, 2] > 0.05]
    projected = optical @ k.T
    pixels = np.rint(projected[:, :2] / projected[:, 2:]).astype(int)
    inside = (pixels >= 0).all(axis=1) & (pixels < image_size).all(axis=1)
    pixels, predicted = pixels[inside], optical[inside, 2]
    # One vote per image pixel. Use the nearest reference depth if samples collide.
    nearest_first = np.argsort(predicted)
    _, unique = np.unique(pixels[nearest_first], axis=0, return_index=True)
    indices = nearest_first[unique]
    return pixels[indices], predicted[indices]


def measure_surface(world_points, pose, k, depth_mm):
    """Reproject the original surface and verify depth agreement in this frame."""
    if pose is None:
        return {"state": "missing_pose"}
    if depth_mm is None:
        return {"state": "missing_depth"}
    height, width = depth_mm.shape
    pixels, predicted = project_surface(world_points, pose, k, (width, height))
    if len(pixels) < max(MIN_POINTS, 0.5 * len(world_points)):
        return {"state": "outside_view"}
    measured = depth_mm[pixels[:, 1], pixels[:, 0]] * 0.001
    valid = measured > 0.05
    residual = measured - predicted
    agrees = valid & (np.abs(residual) <= DEPTH_TOLERANCE_M)
    nearer = valid & (residual < -DEPTH_TOLERANCE_M)
    result = {
        "projected": len(pixels),
        "valid": int(np.count_nonzero(valid)),
        "agrees": int(np.count_nonzero(agrees)),
        "nearer": int(np.count_nonzero(nearer)),
    }
    if result["nearer"] >= 0.35 * len(pixels):
        return {"state": "occluded", **result}
    if result["agrees"] < max(MIN_POINTS, 0.65 * len(pixels)):
        return {"state": "no_agreement", **result}
    return {"state": "measured", "pixels": pixels[agrees].tolist(), **result}
