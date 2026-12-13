"""Compare two pinned advisory runs on the same reviewed development targets."""

import argparse
import json
from pathlib import Path

from scripts.evaluation.compare_human_detection import score_boxes
from scripts.evaluation.evaluate_three_wheeler_promotion import TARGET, digest, read
from scripts.laptop_demo import ROOT


def transition(review, previous, current):
    truth = [item["box"] for item in review["boxes"] if item["label"] == TARGET]

    def matched(items):
        result = score_boxes(truth, [item["box"] for item in items])
        return {item["truth_index"] for item in result["matches"]}

    a, b = matched(previous), matched(current)
    return {"kept": len(a & b), "lost": len(a - b), "gained": len(b - a),
            "missed_by_both": len(truth) - len(a | b)}


def compare(old, new):
    receipts = [read(folder / "aggregate.json") for folder in (old, new)]
    if receipts[0]["input_sha256"] != receipts[1]["input_sha256"]:
        raise ValueError("Mismatched development inputs")
    result = {"receipts_sha256": [digest(folder / "aggregate.json") for folder in (old, new)]}
    for key, dataset, pin in (("december_06", "indian_three_wheeler_promotion_v1", "historical_freeze"),
                              ("december_11", "indian_three_wheeler_followup_freeze_v1", "expanded_freeze")):
        base = ROOT / "datasets" / dataset
        freeze = base / "freeze.json"
        if digest(freeze) != receipts[0]["input_sha256"][pin]:
            raise ValueError("Mismatched freeze")
        for name in ("manifest.json", "reviews.json"):
            if digest(base / name) != read(freeze)["sha256"][name]:
                raise ValueError("Mismatched review inputs")
        reviews = read(base / "reviews.json")
        runs = []
        for folder, receipt in zip((old, new), receipts, strict=True):
            path = folder / f"{key}.predictions.local.json"
            if digest(path) != receipt["development"][key]["prediction_sha256"]:
                raise ValueError("Mismatched prediction file")
            runs.append(read(path))
        if runs[0]["primary"] != runs[1]["primary"]:
            raise ValueError("Primary proposals changed")
        result[key] = {}
        for row in read(base / "manifest.json")["frames"]:
            image = row["image_sha256"]
            values = transition(reviews[image], *(run["advisories"][image] for run in runs))
            totals = result[key].setdefault(row["timeofday"], {})
            for name, count in values.items():
                totals[name] = totals.get(name, 0) + count
        for light, totals in result[key].items():
            for receipt, delta in zip(receipts, ("lost", "gained"), strict=True):
                counts = receipt["development"][key]["new_advisory"]["lighting"][light][TARGET]
                if totals["kept"] + totals[delta] != counts["tp"]:
                    raise ValueError("Transition disagrees with aggregate")
                totals["previous" if delta == "lost" else "current"] = {
                    k: counts[k] for k in ("tp", "fp", "fn", "truth")}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.previous, args.current), indent=2))
