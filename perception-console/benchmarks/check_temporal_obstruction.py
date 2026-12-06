"""Compare single-observation and consecutive-evidence markers on saved recordings."""

import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
from PIL import Image, ImageDraw

from check_obstruction_replay import score_doorway, score_two_objects
from foreground_depth import PERSON_BGR, decode, member
from rgbd_pose_registration import read_intrinsics, read_pose
from temporal_obstruction import MarkerConfirmation, make_surface_patch, measure_surface, project_surface


STORE_CASES = (
    ("shelf", 94, 107, (459, 316)),
    ("shelf-and-crossing", 207, 223, (493, 339)),
    ("stacked-cartons", 231, 242, (416, 384)),
)
REVIEW_FRAMES = (94, 100, 213, 217, 233, 237)


def read_depth(archive, index):
    return decode(member(archive, index, "Depth", "depth.png"), cv2.IMREAD_UNCHANGED)


def annotated_person_fraction(archive, index, points, pose, k, depth):
    height, width = depth.shape
    pixels, _ = project_surface(points, pose, k, (width, height))
    if not len(pixels):
        return None
    segmentation = decode(member(archive, index, "Label/Semantic", "png"), cv2.IMREAD_COLOR)
    x, y = pixels.T
    return round(float(np.mean(np.all(segmentation[y, x] == PERSON_BGR, axis=1))), 3)


def draw_frame(archive, row):
    index = row["sample"]
    frame = Image.open(BytesIO(member(archive, index, "RGB", "color.png"))).convert("RGB")
    pixels = row["marker"].get("pixels")
    if pixels:
        draw = ImageDraw.Draw(frame)
        low = np.min(pixels, axis=0) - 3
        high = np.max(pixels, axis=0) + 3
        draw.rectangle([*low.tolist(), *high.tolist()], outline="#41ffea", width=5)
    frame.thumbnail((480, 270))
    return frame


def review_sheet(archive, rows, output):
    width, height = 480, 302
    sheet = Image.new("RGB", (width * 2, height * ((len(REVIEW_FRAMES) + 1) // 2)), "#1a2025")
    draw = ImageDraw.Draw(sheet)
    by_index = {row["sample"]: row for row in rows}
    for index, frame in enumerate(REVIEW_FRAMES):
        row = by_index[frame]
        x, y = (index % 2) * width, (index // 2) * height
        sheet.paste(draw_frame(archive, row), (x, y))
        state = row["marker"]["state"].replace("_", " ").title()
        draw.text((x + 10, y + 280), f"Recorded frame {row['sample']}  |  {state}", fill="white", font_size=16)
    sheet.save(output, quality=91)


def score_store(archive, output):
    k = read_intrinsics(archive)
    all_rows, summaries = [], {}
    for name, start, end, seed in STORE_CASES:
        first_pose = read_pose(archive, start)
        points = make_surface_patch(read_depth(archive, start), first_pose, k, seed)
        gate = MarkerConfirmation(max_gap=1)
        rows = []
        for index in range(start, end + 1):
            pose, depth = read_pose(archive, index), read_depth(archive, index)
            evidence = measure_surface(points, pose, k, depth)
            marker = gate.observe(index, index, ("THUDPP_CAPTURE_2", name), evidence)
            # The publisher's independent pixels are read only after making the decision.
            person = annotated_person_fraction(archive, index, points, pose, k, depth)
            rows.append({
                "sample": index,
                "depth_state": evidence["state"],
                "marker": marker,
                "any_depth_baseline": evidence.get("projected", 0) >= 12
                and evidence.get("valid", 0) >= 0.65 * evidence["projected"],
                "published_person_fraction": person,
            })
        confirmed = [row for row in rows if row["marker"]["state"] == "confirmed"]
        blocked = [row for row in rows if (row["published_person_fraction"] or 0) >= 0.65]
        summaries[name] = {
            "input_samples": len(rows), "depth_states": dict(Counter(row["depth_state"] for row in rows)),
            "confirmed_samples": len(confirmed),
            "first_confirmed_sample": confirmed[0]["sample"] if confirmed else None,
            "person_dominant_samples": len(blocked),
            "any_depth_markers_on_person": sum(row["any_depth_baseline"] for row in blocked),
            "confirmed_markers_on_person": sum(row["marker"]["state"] == "confirmed" for row in blocked),
        }
        all_rows.extend(rows)
    assert summaries["shelf"]["confirmed_samples"] >= 8
    occlusion = summaries["shelf-and-crossing"]
    assert occlusion["confirmed_samples"] >= 2 and occlusion["person_dominant_samples"] >= 3
    assert occlusion["confirmed_markers_on_person"] == 0
    assert summaries["stacked-cartons"]["depth_states"].get("outside_view", 0) >= 4
    review_sheet(archive, all_rows, output / "recorded-marker-review.jpg")
    return {"source": "THUDPP_STORE_CAPTURE_2", "clock": "FRAME_INDEX", "windows": summaries, "frames": all_rows}


def score_real_depth_faults(archive):
    k = read_intrinsics(archive)
    start, seed = 94, (459, 316)
    reference = make_surface_patch(read_depth(archive, start), read_pose(archive, start), k, seed)
    gate = MarkerConfirmation(max_gap=1)
    states, depth_states = [], []
    for index in range(94, 104):
        depth, pose = read_depth(archive, index), read_pose(archive, index)
        if index == 97:
            depth = None
        if index == 101:
            pose = None
        evidence = measure_surface(reference, pose, k, depth)
        result = gate.observe(index, index, ("THUDPP_CAPTURE_2", "fault-shelf"), evidence)
        states.append(result["state"])
        depth_states.append(evidence["state"])
    assert states == ["tentative", "tentative", "confirmed", "missing_depth", "tentative",
                      "tentative", "confirmed", "missing_pose", "tentative", "tentative"]
    return {"source": "REAL_REPLAY_WITH_INJECTED_FAULTS", "start": start,
            "depth_states": depth_states, "marker_states": states}


def score_tracked_markers(report, source):
    gate = MarkerConfirmation(max_gap=250)
    rows = []
    for index, row in enumerate(report["frames"]):
        camera = row["camera"]
        key = (source, row["event_id"], *row["track_ids"], camera.get("frame"))
        evidence = ({"state": "measured", "pixels": camera["pixels"]}
                    if camera["state"] == "projected" else {"state": camera["state"]})
        result = gate.observe(index, row["stamp_ms"], key, evidence)
        rows.append({
            "stamp_ms": row["stamp_ms"], "range_state": row["state"], "event_id": row["event_id"],
            "track_ids": row["track_ids"], "camera_state": camera["state"], "marker_state": result["state"],
        })
    first_projected = next(row["stamp_ms"] for row in rows if row["camera_state"] == "projected")
    confirmed = [row for row in rows if row["marker_state"] == "confirmed"]
    return {
        "source": source,
        "raw_projections": sum(row["camera_state"] == "projected" for row in rows),
        "confirmed_projections": len(confirmed),
        "first_confirmation_delay_ms": confirmed[0]["stamp_ms"] - first_projected if confirmed else None,
        "frames": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Local THUD++ RGB-D ZIP")
    parser.add_argument("doorway_capture", type=Path, help="Recorded Gazebo doorway pass 4")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.archive) as archive:
        store = score_store(archive, args.output)
        faults = score_real_depth_faults(archive)
    doorway = score_tracked_markers(score_doorway(args.doorway_capture, args.output), "GAZEBO_RECORDED")
    scripted = score_tracked_markers(score_two_objects(), "SCRIPTED_RANGE_REPLAY")
    assert doorway["raw_projections"] == 7 and doorway["confirmed_projections"] == 5
    assert doorway["first_confirmation_delay_ms"] == 400
    assert all(row["range_state"] == "matched" and row["marker_state"] == "unavailable"
               for row in scripted["frames"][8:10])
    report = {"recorded_rgbd": store, "injected_faults": faults, "doorway": doorway, "scripted": scripted}
    (args.output / "temporal-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: {k: v for k, v in value.items() if k != "frames"}
                      for key, value in report.items()}, indent=2))


if __name__ == "__main__":
    main()
