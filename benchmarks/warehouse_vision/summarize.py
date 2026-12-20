"""Generate aggregate evidence for the paired experiment after audit.py passes."""
import json
from pathlib import Path
from statistics import median
from score import score

read = lambda path: json.loads(Path(path).read_text())
summary = dict(world=read("truth.json")["world_sha256"],
               detector=read("det/independent.json")["weights"],
               ocr=read("ocr/independent.json")["models"], models={})
for tag in ("2b-q4_K_M", "4b"):
    block = summary["models"][tag] = {}
    reference = None
    for prefix in ("pilot/forward", "forward", "reverse", "pipeline"):
        path = Path(prefix + tag + ".jsonl")
        data = block[prefix] = score(path)
        cold, *warm = list(map(json.loads, path.read_text().splitlines()))
        assert all(r["digest"] == block.setdefault("digest", cold["digest"]) for r in warm)
        data["truncated"] = sum(r["response"]["done_reason"] == "length" for r in warm)
        data["warm_ms"] = [round(r["wall_ms"], 1) for r in warm]
        data["cached_tokens"] = [r["response"].get("prompt_eval_cached_count", 0) for r in warm]
        if prefix == "pilot/forward":
            continue
        current = {r["file"]: (r["prompt_sha256"], r["prediction"]) for r in warm}
        if reference is None:
            reference = current
        assert current == reference
        if prefix == "pipeline":
            assert all(r["response"]["done_reason"] == "stop" for r in warm)
            data["warm_pipeline_ms"] = [round(r["pipeline_ms"], 1) for r in warm]
            data["median_pipeline_ms"] = round(median(r["pipeline_ms"] for r in warm), 1)
            for idx, name in enumerate(("detector", "ocr")):
                data[name+"_sampled_max_rss_mib"] = round(max(r["stages"][idx][1] for r in warm)/2**20, 1)
                data[name+"_median_ms"] = round(1000*median(r["stages"][idx][2] - (r["stages"][0][2] if idx else 0) for r in warm), 1)
            print(tag, data)
Path("summary.json").write_text(json.dumps(summary, indent=2) + "\n")
