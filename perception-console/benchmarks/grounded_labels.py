"""Gate offline text-guided box proposals on the current measured obstruction."""

import numpy as np


PHRASES = {
    "person": "person",
    "handcart": "cart",
    "street vendor cart": "cart",
    "vegetable cart": "cart",
    "stack of bricks": "construction materials",
    "pile of concrete rubble": "construction materials",
    "shelving unit": "shelf",
    "cardboard box": "box",
    "stack of cardboard boxes": "box",
    "pallet": "pallet",
    "crate": "crate",
}
CLASSES = set(PHRASES.values())
PARTIAL_PHRASES = {
    "cart": "cart", "vendor cart": "cart", "bricks": "construction materials",
    "concrete rubble": "construction materials", "rubble": "construction materials",
    "shelf": "shelf", "shelving": "shelf", "box": "box", "cardboard boxes": "box",
}
DETECTION_FLOOR = 0.30
SUPPORT_FRACTION = 0.65
COMPETING_SCORE_GAP = 0.08


def choose_hint(key, packet, returns, image_size, mask=None, allowed_labels=CLASSES):
    """Suggest a label only for a fresh same-track result with spatial support."""
    if key is None or packet.get("key") != key or len(returns) < 3:
        return {"state": "unavailable"}
    width, height = image_size
    points = np.asarray(returns, dtype=float)
    inside = np.isfinite(points).all(axis=1) & (points >= 0).all(axis=1) & (points < image_size).all(axis=1)
    points = np.unique(np.floor(points[inside]).astype(int), axis=0)
    if len(points) < 3:
        return {"state": "unavailable"}
    if mask is not None:
        if mask.shape != (height, width) or np.mean(mask[points[:, 1], points[:, 0]]) < SUPPORT_FRACTION:
            return {"state": "unavailable"}
        mask_pixels = np.count_nonzero(mask)

    best = {}
    for detection in packet["detections"]:
        label, score = detection["label"], detection["score"]
        box = np.asarray(detection["box"], dtype=float)
        if (label not in allowed_labels or not np.isfinite(score) or not DETECTION_FLOOR <= score <= 1
                or box.shape != (4,) or not np.isfinite(box).all()):
            continue
        left, top, right, bottom = np.clip(box, 0, [width, height, width, height])
        area = (right - left) * (bottom - top)
        if right <= left or bottom <= top or area > 0.70 * width * height:
            continue
        x, y = points.T
        covered = (x >= left) & (x < right) & (y >= top) & (y < bottom)
        if np.mean(covered) < SUPPORT_FRACTION:
            continue
        if mask is not None:
            x0, y0 = np.floor([left, top]).astype(int)
            x1, y1 = np.ceil([right, bottom]).astype(int)
            overlap = np.count_nonzero(mask[y0:y1, x0:x1])
            if overlap < 0.55 * mask_pixels or overlap < 0.18 * area:
                continue
        if label not in best or score > best[label]["score"]:
            best[label] = {"label": label, "score": score, "box": [left, top, right, bottom]}
    choices = sorted(best.values(), key=lambda candidate: candidate["score"], reverse=True)
    if not choices:
        return {"state": "no_supported_label"}
    if len(choices) > 1 and choices[0]["score"] - choices[1]["score"] <= COMPETING_SCORE_GAP:
        return {"state": "ambiguous"}
    return {"state": "suggested", **choices[0]}
