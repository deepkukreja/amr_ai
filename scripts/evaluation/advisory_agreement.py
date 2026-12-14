"""Replay a two-classifier agreement rule on consumed development proposals."""

import json
from pathlib import Path

from scripts.evaluation.evaluate_three_wheeler_advisories import summarize, suppress_duplicates
from scripts.evaluation.evaluate_three_wheeler_promotion import digest, read
from scripts.laptop_demo import ROOT


def combine(previous, lower, strict):
    if previous["primary"] != lower["primary"] or lower["primary"] != strict["primary"]:
        raise ValueError("Mismatched COCO proposals")
    raw, selected = {}, {}
    for image in lower["primary"]:
        support = {r["proposal_index"] for r in previous["raw_advisories"][image]}
        high = strict["raw_advisories"][image]
        indices = {r["proposal_index"] for r in high}
        items = high + [r for r in lower["raw_advisories"][image]
                        if r["proposal_index"] in support - indices]
        raw[image] = sorted(items, key=lambda r: r["proposal_index"])
        selected[image] = suppress_duplicates(raw[image])
    return {"primary": lower["primary"], "raw_advisories": raw, "advisories": selected}


def save_or_verify(path, value):
    if path.exists():
        if read(path) != value:
            raise ValueError("Replay mismatch")
    else:
        with path.open("x") as stream:
            stream.write(json.dumps(value, indent=2) + "\n")


def main():
    local = ROOT / "results/local"
    out = local / "advisory_agreement_v3"
    out.mkdir(exist_ok=True)
    sources = {}
    for name, day in (("advisory_natural_v2", "20261213"), ("advisory_midpoint_v3", "20261214"),
                      ("advisory_urban_v3", "20261214")):
        sources[name] = read(ROOT / "results/research" / day / (name + ".json"))
    pins = sources["advisory_urban_v3"]["input_sha256"]
    if any(r["input_sha256"] != pins for r in sources.values()):
        raise ValueError("Different development sets")
    low = sources["advisory_midpoint_v3"]["tuning_midpoint"]["cutoff"]
    result = {"input_sha256": pins, "source_sha256": digest(Path(__file__)),
              "rule": "strict union (midpoint intersect natural) by frame and proposal before deduplication",
              "promotion": "retain_coco", "development": {}, "sources": {}}
    for key, folder, role, source in (
        ("december_06", "indian_three_wheeler_promotion_v1", "historical", "three_wheeler_promotion_v1_reference"),
        ("december_11", "indian_three_wheeler_followup_freeze_v1", "expanded", "three_wheeler_fixed_reserve_20261212"),
    ):
        base = ROOT / "datasets" / folder
        freeze = base / "freeze.json"
        original = local / source / "predictions.local.json"
        if digest(freeze) != pins[role + "_freeze"] or digest(original) != pins[role + "_predictions"]:
            raise ValueError("Development inputs changed")
        for filename in ("manifest.json", "reviews.json"):
            if digest(base / filename) != read(freeze)["sha256"][filename]:
                raise ValueError("Review changed")
        inputs = []
        for name, receipt in sources.items():
            path = local / name / f"{key}.predictions.local.json"
            if digest(path) != receipt["development"][key]["prediction_sha256"]:
                raise ValueError("Saved predictions changed")
            result["sources"].setdefault(name, {})[key] = digest(path)
            inputs.append(read(path))
        predictions = combine(*inputs)
        saved = read(original)
        summary = summarize(read(base / "manifest.json"), read(base / "reviews.json"),
                            saved["0"] if role == "historical" else saved, predictions, low)
        dest = out / f"{key}.predictions.local.json"
        save_or_verify(dest, predictions)
        summary["prediction_sha256"] = digest(dest)
        result["development"][key] = summary
    save_or_verify(out / "aggregate.json", result)


if __name__ == "__main__":
    main()
