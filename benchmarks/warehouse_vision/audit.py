"""Verify source linkage, cross-run identity and paired outcomes without score.py."""
import hashlib
import json
import statistics
from pathlib import Path

read = lambda path: json.loads(Path(path).read_text())
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
truth = read("truth.json")["images"]
assert len(set(row["sha256"] for row in truth.values())) == 8
assert sha("hints.json") == sha("repeat.json")
assert sha("sim/views.sdf") == read("truth.json")["world_sha256"]
for source in ("results", "independent"):
    det = read("det/" + source + ".json")
    ocr = read("ocr/" + source + ".json")
    seen = set()
    for item in det["images"]:
        key = item["image"]
        assert key not in seen
        seen.add(key)
        scene = truth[key]
        line = ocr["images"][key]
        assert item["sha256"] == line["sha256"] == scene["sha256"] == sha("scenes/" + key)
        assert scene["source_ns"] > 0 and item["hw"] == [540, 960]
        assert not item["boxes"]
        labels = [scene["target"]] + scene["adjacent"]
        assert len(line["lines"]) == sum(obj["id"] is not None for obj in labels)
        for obj in labels:
            x1, y1, x2, y2 = obj["region_xyxy"]
            matched = []
            for obs in line["lines"]:
                x, y = map(statistics.mean, zip(*obs["polygon"]))
                if x1 <= x <= x2 and y1 <= y <= y2:
                    matched.append(obs["text"])
            assert matched == ([obj["id"]] if obj["id"] else [])
    assert seen == set(truth)
    print(source, "det,ocr warm medians ms and peak MiB",
          statistics.median(r["wall_ms"] for r in det["images"][1:]),
          statistics.median(r["elapsed_ms"] for r in list(ocr["images"].values())[1:]),
          det["peak_rss_bytes"]/2**20,
          max(r["process_peak_bytes"] for r in ocr["images"].values())/2**20)

prompts = {}
for tag in ("2b-q4_K_M", "4b"):
    runs = []
    for prefix in ("forward", "reverse"):
        path = Path(prefix + tag + ".jsonl")
        rows = [json.loads(l) for l in path.read_text().splitlines()]
        assert len(rows) == 9 and rows[0]["cold"]
        outcomes = {}
        for r in rows[1:]:
            k = r["file"]
            assert not r["cold"] and k not in outcomes
            assert r["model"] == "qwen3.5:" + tag
            assert r["sha256"] == truth[k]["sha256"]
            assert prompts.setdefault(k, r["prompt_sha256"]) == r["prompt_sha256"]
            assert r["response"]["done"] and r["response"]["done_reason"] == "stop"
            pred = json.loads(r["response"]["message"]["content"])
            assert pred == r["prediction"]
            outcomes[k] = pred
        assert set(outcomes) == set(truth)
        correct = [k for k, pred in outcomes.items() if pred == {field: truth[k]["target"][field] for field in ("object_class","color","id")}]
        print(path, len(correct), "exact, errors", sorted(set(truth)-set(correct)))
        runs.append(outcomes)
    print(tag, "changed between runs", [k for k in truth if runs[0][k] != runs[1][k]])
