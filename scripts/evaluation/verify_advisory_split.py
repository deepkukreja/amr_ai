"""Rebuild the night advisory split receipt without loading models or scoring images."""

import argparse
import json
from pathlib import Path

from scripts.evaluation.audit_advisory_fit import conflicts, extend
from scripts.evaluation.evaluate_three_wheeler_promotion import (
    SOURCE_REVISION, audit_splits, digest, read,
)
from scripts.laptop_demo import ROOT


def verify():
    datasets = ROOT / "datasets"
    receipt = read(ROOT / "results/research/20261213/advisory_night_fit_v1.json")
    old = datasets / "indian_three_wheeler_promotion_v1"
    new = datasets / "indian_three_wheeler_followup_freeze_v1"
    traces = {}
    for folder, key in ((old, "historical_freeze"), (new, "expanded_freeze")):
        freeze = folder / "freeze.json"
        if digest(freeze) != receipt["input_sha256"][key]:
            raise ValueError("Freeze changed")
        for name, expected in read(freeze)["sha256"].items():
            if digest(folder / name) != expected:
                raise ValueError("Frozen file changed")
        traces.update(read(folder / "provenance.json")["gps"])
    groups = read(new / "fit.json")
    gps = (Path.home() / ".cache/huggingface/hub/datasets--thirdeyelabs--indian-road-dataset"
           / "snapshots" / SOURCE_REVISION / "gps/gps_tracks.json")
    tracks, extension = extend(groups, datasets / "indian_advisory_night_fit_v1", gps, ROOT)
    if extension != receipt["extension"]:
        raise ValueError("Training extension differs from the published audit")
    traces.update(tracks)
    row = groups["train"][-1]
    duplicate = conflicts(row, [row], traces)
    if not {"clip", "content"} <= duplicate:
        raise ValueError("Duplicate control escaped")
    result = {"duplicate_control": sorted(duplicate), "extension": extension}
    for folder, name in ((old, "december_06"), (new, "december_11")):
        groups["holdout"] = read(folder / "manifest.json")["frames"]
        result[name] = audit_splits(groups, traces)
        if result[name] != receipt["fit_to_" + name + "_audit"]:
            raise ValueError("Route or sequence evidence differs")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = verify()
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print("Both development splits verified. Duplicate rejected. Historical GPS coverage incomplete.")
