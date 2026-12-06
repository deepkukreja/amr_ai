"""Score geometry association against Gazebo reference poses and held-out cases."""

import argparse
import base64
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

from obstruction_tracks import ObstructionReplay, eligible_returns


FRONT_OFFSET = (0.25, 0, 0.92)
FRONT_FRAME = "rbw_rig/body/front"


def nearest_point(frame):
    points = eligible_returns(frame["cloud"], frame["pose"])
    if len(points) == 0:
        return None
    distance = np.linalg.norm(points[:, :2] - [frame["pose"]["x"], frame["pose"]["y"]], axis=1)
    return points[np.argmin(distance), :2]


def matches(point, reference):
    return point is not None and np.max(np.abs(np.asarray(point)[:2] - reference)) <= 0.24


def measure(observer, frames):
    rows = []
    times = []
    for frame in frames:
        start = perf_counter()
        rows.append(observer.observe(frame))
        times.append(1000 * (perf_counter() - start))
    return rows, round(float(np.median(times)), 3)


def review_image(output, frames, rows):
    pairs = [(frame, row) for frame, row in zip(frames, rows) if row["camera"]["state"] == "projected"]
    canvas = Image.new("RGB", (2 * 480, ((len(pairs) + 1) // 2) * 316), "#171d23")
    draw = ImageDraw.Draw(canvas)
    corroborated = 0
    for i, (frame, row) in enumerate(pairs):
        image = Image.open(BytesIO(base64.b64decode(frame["camera"]["jpeg"]))).convert("RGB")
        bounds = row["camera"]["bounds_px"]
        red, green, blue = np.moveaxis(np.asarray(image.crop(bounds), dtype=float), -1, 0)
        # Use the recorded fixture's orange jacket as independent image evidence.
        jacket = (red > 1.35 * green) & (green > 1.35 * blue) & (red > 100)
        corroborated += int(np.count_nonzero(jacket) >= 10)
        px = ImageDraw.Draw(image)
        px.rectangle(bounds, outline="#57f3df", width=3)
        x, y = (i % 2) * 480, (i // 2) * 316
        canvas.paste(image, (x, y))
        draw.text((x + 12, y + 297), f"Track {row['track_ids'][0]}   |   {row['stamp_ms']} ms   |   LiDAR returns",
                  fill="#ffffff")
    canvas.save(output)
    return corroborated


def score_doorway(capture, output):
    frames = json.loads((capture / "replay.json").read_text(encoding="utf-8"))["frames"]
    calibration = json.loads((capture / "fixture-truth.json").read_text(encoding="utf-8"))
    k = np.asarray(calibration["cameraK"]).reshape(3, 3)
    rows, median_ms = measure(ObstructionReplay(k, FRONT_FRAME, FRONT_OFFSET), frames)
    # Use the independent simulator samples only after the observer has run.
    reference = calibration["poses"]
    counts = Counter()
    baseline = Counter()
    observed = []
    first_expected = None
    first_correct = None
    for frame, row in zip(frames, rows):
        stamp = frame["stampMs"]
        sample = min(reference, key=lambda pose: abs(pose["stampMs"] - stamp))
        assert abs(sample["stampMs"] - stamp) <= 45
        actor = np.asarray(sample["crossing"])
        # Fixture scoring uses the model centre, allowing an edge band for
        # partial LiDAR returns and the jacket's physical width.
        if 0.57 < abs(actor[1]) <= 0.77:
            counts["boundary"] += 1
            continue
        expected = abs(actor[1]) <= 0.57 and 0 < actor[0] - sample["rig"][0] <= 4.77
        if expected:
            first_expected = stamp if first_expected is None else first_expected
            baseline["correct" if matches(nearest_point(frame), actor) else "wrong"] += 1
        if row["state"] == "matched":
            if expected and matches(row["candidates"][0]["center_m"], actor):
                counts["correct"] += 1
                first_correct = stamp if first_correct is None else first_correct
                observed.extend(row["track_ids"])
            else:
                counts["wrong"] += 1
        elif expected:
            counts["ambiguous" if row["state"] == "ambiguous" else "unavailable"] += 1
        else:
            counts[f"non_blocking_{row['state']}"] += 1
    physical = [row for row in rows if row["state"] == "matched"]
    assert counts["correct"] >= 5 and counts["wrong"] == counts["unavailable"] == counts["ambiguous"] == 0
    assert len(set(observed)) == 1
    assert all(row["camera"]["state"] == "projected" for row in physical)
    overlap = review_image(output / "doorway-markers.png", frames, rows)
    assert overlap == len(physical)
    return {
        "source": "GAZEBO_RECORDED_DOORWAY",
        "samples": len(frames),
        "scoring": dict(counts),
        "nearest_point_on_expected_blockage": dict(baseline),
        "track_id_swaps": sum(left != right for left, right in zip(observed, observed[1:])),
        "projected_markers_overlapping_jacket": overlap,
        "first_match_after_first_label_ms": first_correct - first_expected,
        "median_observer_ms": median_ms,
        "frames": rows,
    }


def fixture_surface(x, y, half_width):
    return [[x, y + offset, z]
            for offset in np.linspace(-half_width, half_width, 5)
            for z in (0.55, 0.72, 0.89, 1.06)]


def score_two_objects():
    k = [[270, 0, 240], [0, 270, 144], [0, 0, 1]]
    straight = [[0, 0], [5, 0]]
    detour = [[0, 0], [0.8, -1.15], [5, -1.15]]
    box_center = [2.65, 0.06]
    box = fixture_surface(*box_center, 0.25)
    distractor = fixture_surface(1.05, 0.86, 0.13)
    # The expected states are scripted independently of the observer.
    phases = [
        ("approach", 1.10, "not_observed"),
        ("box appears", 0.94, "matched"),
        ("person beside the route", 0.70, "matched"),
        ("person enters the route", 0.44, "ambiguous"),
        ("both block", 0.22, "ambiguous"),
        ("both block", 0.00, "ambiguous"),
        ("both block", -0.22, "ambiguous"),
        ("person leaves the route", -0.44, "ambiguous"),
        ("detour and camera gap", -0.68, "matched"),
        ("stale camera", -0.90, "matched"),
        ("camera returns", -1.10, "matched"),
        ("range gap", -1.32, "unavailable"),
        ("range returns", -1.54, "matched"),
    ]
    frames = []
    for index, (_, person_y, _) in enumerate(phases):
        stamp = 1000 + 200 * index
        points = distractor + fixture_surface(1.65, person_y, 0.10) + (box if index else [])
        frames.append({
            "session": "two-object-fixture", "clock": "FIXTURE", "frame": "map", "stampMs": stamp,
            "pose": {"x": 0, "y": 0, "yaw": 0, "stampMs": stamp},
            "cloud": None if index == 11 else {"frame": "map", "stampMs": stamp, "points": points},
            "camera": None if index == 8 else {
                "frame": FRONT_FRAME, "stampMs": stamp - (200 if index == 9 else 0),
                "width": 480, "height": 288,
            },
            "plan": {"frame": "map", "stampMs": stamp, "points": detour if index >= 8 else straight},
        })
    rows, median_ms = measure(ObstructionReplay(k, FRONT_FRAME, FRONT_OFFSET), frames)
    expected_ids = rows[1]["track_ids"]
    assert len(expected_ids) == 1
    assert all(row["event_id"] == rows[1]["event_id"] for row in rows[1:])
    assert all(row["path_stamp_ms"] == rows[1]["stamp_ms"] for row in rows[1:])
    baseline = Counter()
    counts = Counter()
    for frame, row, (name, _, expected) in zip(frames, rows, phases):
        row["phase"] = name
        assert row["state"] == expected, (name, row)
        if expected == "matched":
            assert matches(row["candidates"][0]["center_m"], box_center), (name, row)
            assert row["track_ids"] == expected_ids
            counts["correct"] += 1
            baseline["correct" if matches(nearest_point(frame), box_center) else "wrong"] += 1
        else:
            counts[expected] += 1
    assert all(row["camera"] == {"state": "unavailable"} for row in rows[8:10])
    assert rows[10]["camera"]["state"] == rows[12]["camera"]["state"] == "projected"
    return {
        "source": "SCRIPTED_RANGE_FIXTURE", "samples": len(rows), "scoring": dict(counts),
        "nearest_point_on_expected_blockage": dict(baseline), "track_id_swaps": 0,
        "median_observer_ms": median_ms, "frames": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("doorway_capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    report = {
        "doorway": score_doorway(args.doorway_capture, args.output),
        "two_objects": score_two_objects(),
    }
    (args.output / "obstruction-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: {key: value for key, value in metrics.items() if key != "frames"}
                      for name, metrics in report.items()}, indent=2))


if __name__ == "__main__":
    main()
