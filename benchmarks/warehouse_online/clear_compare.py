"""Compare complete encounters; count silence separately from interruptions."""
from pathlib import Path
from statistics import median
import json
import sys
from unseen_review import load


def summarize(report):
    runs=report["runs"][:6]
    targets=[t for r in runs for t in r["targets"]]
    assert len(targets)==12
    starts=[e for r in runs for e in r["replies"] if e["blocks"]]
    finished=[e for e in starts if e["status"]=="finished"]
    assert all(t["starts"]<=1 for r in report["runs"] for t in r["targets"])
    assert all(r["zero_motion"] for r in report["runs"])
    assert len(starts)==sum(t["starts"] for t in targets)
    return dict(ordinary=len(targets),silent=len(targets)-len(starts),
                partial=len(starts)-len(finished),finished=len(finished),
                fresh=sum(e["strict"]=="verified" for e in finished),
                passed=sum(int(t["passed"]) for t in targets),
                median_first_block_ms=round(median(e["presence_to_start_ms"] for e in starts),2) if starts else None,
                first_query_ms=[r["replies"][0]["qwen_ms"] if r["replies"] else None for r in runs],
                expiry_intervals=sum(r["deadline_gaps"] for r in runs),
                blocked_restarts=sum(e["status"]=="guard_duplicate" for e in report["runs"][6]["replies"]),
                held_print_silent=report["runs"][7]["targets"][0]["passed"])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    old,new=[load(Path(p)) for p in sys.argv[1:]]
    assert old["fixture"]==new["fixture"]
    for a,b in zip(old["runs"],new["runs"],strict=True):
        assert a["name"]==b["name"] and a["view"]["yaw_deg"]==b["view"]["yaw_deg"]
        assert [t["id"] for t in a["targets"]]==[t["id"] for t in b["targets"]]
    print(json.dumps(dict(previous=summarize(old),candidate=summarize(new)),indent=2))
