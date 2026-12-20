"""Read-only image-time evidence for the co-located, level Gazebo fixture."""
import numpy as np


def evaluate(depth, ranges, angles, fx, stamps, now, cx=None, cy=None):
    def unknown(reason):
        return dict(state="unverified", reason=reason)

    if (not isinstance(stamps, (tuple, list)) or len(stamps) != 3 or
            not all(type(t) is int and t > 0 for t in stamps) or len(set(stamps)) != 1):
        return unknown("unsynchronized")
    if type(now) is not int or not 0 <= now - stamps[0] <= 250_000_000:
        return unknown("age")
    if depth is None or ranges is None or angles is None or fx is None:
        return unknown("missing input")
    if depth.ndim != 2 or angles.ndim != 1 or ranges.shape != angles.shape:
        return unknown("shape")
    h, w = depth.shape
    cx = (w - 1)/2 if cx is None else cx
    cy = (h - 1)/2 if cy is None else cy
    if not (np.isfinite(fx) and fx > 0 and 0 < cx < w and 3 < cy < h-4):
        return unknown("calibration")
    # Gazebo depth is axial. Project each horizontal range onto the optical row.
    idx = np.flatnonzero(np.isfinite(angles) & (abs(angles) < np.pi/2))
    cols = np.rint(cx - fx * np.tan(angles[idx])).astype(int)
    visible = (cols >= 0) & (cols < w)
    idx, cols = idx[visible], cols[visible]
    a = angles[idx]
    if len(a) < 5 or np.any(np.diff(a) <= 0) or min(a) > -.14 or max(a) < .14:
        return unknown("scan coverage")
    row = round(cy)
    z = np.median(depth[row-2:row+3, :], axis=0)
    x = ranges[idx] * np.cos(a)
    y = ranges[idx] * np.sin(a)
    valid = np.isfinite(x) & (x > 0)
    ok = np.isfinite(z) & (z > 0)
    scan_hit = valid & (.35 <= x) & (x <= 3.5) & (abs(y) <= .5)
    with np.errstate(invalid="ignore"):
        depth_hit = ok & (.35 <= z) & (z <= 3.5) & (abs(z * (cx-np.arange(w))/fx) <= .5)
        agree = scan_hit & depth_hit[cols] & (abs(z[cols]-x) <= .10)
    hits = np.flatnonzero(agree)
    groups = np.split(hits, np.flatnonzero(np.diff(hits) != 1)+1)
    groups = [g for g in groups if len(g) >= 3 and np.ptp(cols[g]) >= 2]
    if groups:
        g = min(groups, key=lambda v: np.median(x[v]))
        return dict(state="occupied", support=len(g), x_m=float(np.median(x[g])),
                    residual_m=float(np.max(abs(z[cols[g]] - x[g]))),
                    u=[int(min(cols[g])), int(max(cols[g]))], v=row)
    if scan_hit.any() or depth_hit.any():
        return unknown("lack of corroboration")
    if not valid.all() or not ok.all() or np.max(np.diff(a)) > .04 or (x < .35).any() or (z < .35).any():
        return unknown("incomplete slice")
    return dict(state="no_support")


class Freshness:
    """One instance per stream. Never infer freshness from paused simulation time."""
    def __init__(self):
        self.last = None

    def accept(self, frame, stamp, receipt_ns):
        if any(type(t) is not int or t <= 0 for t in (stamp, receipt_ns)):
            return False
        if self.last and (stamp <= self.last[1] or receipt_ns <= self.last[2]):
            return False
        self.last = frame, stamp, receipt_ns
        return True

    def current(self, frame, stamp, now_ns):
        return bool(self.last and (frame, stamp) == self.last[:2] and type(now_ns) is int
                    and 0 <= now_ns - self.last[2] <= 250_000_000)


def report(geo, guess, boxes, lines):
    # This is an observation at source time. No movement or clearance semantics.
    result = dict(state=geo["state"], object_class=None, color=None, id=None)
    if geo["state"] != "occupied":
        return result
    result["object_class"] = "unknown obstruction"
    lo, hi = geo["u"]
    center = (lo+hi)/2
    labels = {"box":"box", "cardboard box":"box", "carton":"box", "cardboard carton":"box",
              "crate":"crate", "plastic crate":"crate", "plastic bin":"crate", "bin":"crate"}
    candidates = []
    for b in boxes:
        x1, y1, x2, y2 = b["xyxy"]
        if (x1 <= center <= x2 and y1 <= geo["v"] <= y2 and
                x2-x1 <= 4*(hi-lo+1) and b["score"] >= .25):
            candidates.append(b)
    if len(candidates) != 1 or not isinstance(guess, dict):
        return result
    box = candidates[0]
    cls = labels.get(box["label"].lower())
    if not cls or cls != guess.get("object_class"):
        return result
    result["object_class"] = cls
    x1, y1, x2, y2 = box["xyxy"]
    ids = []
    for line in lines:
        x, y = np.mean(line["polygon"], axis=0)
        if x1 <= x <= x2 and lo <= x <= hi and y1 <= y <= y2 and line["confidence"] >= .9:
            ids.append(line["text"])
    if len(ids) == 1 and ids[0] == guess.get("id"):
        result["id"] = ids[0]
    return result
