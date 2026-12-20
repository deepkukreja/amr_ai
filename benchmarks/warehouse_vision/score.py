"""Strict score. Missing fields fail even when the corresponding target is null."""
import hashlib
import json
import statistics
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def score(path):
    truth = json.loads(Path("truth.json").read_text())
    assert sha(Path("sim/views.sdf")) == truth["world_sha256"]
    cases = truth["images"]
    rows = list(map(json.loads, Path(path).read_text().splitlines()))
    cold, *warm = rows
    assert cold["cold"] and all(not r["cold"] for r in warm)
    assert len(warm) == len(cases) and set(cases) == {r["file"] for r in warm}
    assert len({r["digest"] for r in rows}) == 1
    scores = {}
    for row in warm:
        name = row["file"]
        assert row["sha256"] == cases[name]["sha256"] == sha(Path("scenes") / name)
        target = cases[name]["target"]
        pred = row["prediction"]
        if not isinstance(pred, dict):
            pred = {}
        match = {key: key in pred and pred[key] == target[key] for key in ("object_class", "color", "id")}
        match["joint"] = all(match.values())
        scores[name] = match
    ms = [r["wall_ms"] for r in warm]
    return dict(model=cold["model"], cold_ms=round(cold["wall_ms"], 1),
                median_ms=round(statistics.median(ms), 1), max_ms=round(max(ms), 1),
                vram_mib=round(max(r["gpu"] for r in rows)/2**20, 1),
                totals={k: sum(m[k] for m in scores.values()) for k in match},
                failures={n: [k for k, b in m.items() if not b] for n, m in scores.items() if not m["joint"]})


if __name__ == "__main__":
    for filename in sys.argv[1:]:
        print(filename, score(filename))
