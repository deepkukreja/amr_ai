"""Score the prior paired replay. Each mode's warm-up and cache hits are excluded from latency."""
from pathlib import Path
from statistics import median
import json
import sys

def summarize(files, truth):
    rows = {}
    for f in files:
        for line in Path(f).read_text().splitlines():
            r = json.loads(line)
            if not r["warmup"]:
                rows.setdefault(r["mode"],[]).append(r)
    summary = {}
    for mode, batch in rows.items():
        groups = {}
        for r in batch:
            groups.setdefault(r["file"],[]).append(r["label"])
        assert all(len(v)==2 and v[0]==v[1] for v in groups.values())
        times = sorted(r["ms"] for r in batch if not r["cached"])
        summary[mode] = dict(n=len(groups), correct=sum(v[0]==truth[k]["target"]["object_class"]
            for k,v in groups.items()), uncached=len(times), median_ms=round(median(times),1),
            max_ms=round(max(times),1), within250=sum(t<=250 for t in times))
    return summary

if __name__ == "__main__":
    truth=json.loads(Path(sys.argv[1]).read_text())["images"]
    result=summarize(["paired.jsonl","paired2.jsonl","classes.jsonl","classes2.jsonl"],truth)
    print(result)
    Path("profile.json").write_text(json.dumps(result,indent=2)+"\n")
