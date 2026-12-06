"""Attach the offline obstruction evidence to its exact recorded doorway capture."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from check_obstruction_replay import FRONT_FRAME, FRONT_OFFSET
from obstruction_tracks import ObstructionReplay
from temporal_obstruction import MarkerConfirmation, confirm_projection


def export(capture_path):
    original = capture_path.read_bytes()
    capture = json.loads(original)
    fixture = json.loads(capture_path.with_name("fixture-truth.json").read_text(encoding="utf-8"))
    observer = ObstructionReplay(np.asarray(fixture["cameraK"]).reshape(3, 3), FRONT_FRAME, FRONT_OFFSET)
    gate = MarkerConfirmation(max_gap=250)
    rows = []
    for index, frame in enumerate(capture["frames"]):
        measurement = observer.observe(frame)
        marker = confirm_projection(gate, index, frame["session"], measurement)
        row = {"stampMs": frame["stampMs"], "state": marker["state"], "streak": marker["streak"]}
        if marker["state"] == "confirmed":
            camera = measurement["camera"]
            row["marker"] = {"stampMs": camera["stamp_ms"], "frame": camera["frame"],
                             "boundsPx": camera["bounds_px"]}
        rows.append(row)
    return {"version": 1, "captureSha256": hashlib.sha256(original).hexdigest(), "frames": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Doorway replay.json")
    args = parser.parse_args()
    target = args.capture.with_name("obstruction-evidence.json")
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(export(args.capture), separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(target)
    print(target)


if __name__ == "__main__":
    main()
