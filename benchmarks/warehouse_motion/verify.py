"""Audit frozen replay against measured motion and full source artifacts."""
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import re
from statistics import median
import numpy as np

from gate import Freshness, evaluate


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def panel(geo, depth, lines):
    """Advisory code on the measured surface only, independent of class and color."""
    if geo["state"] != "occupied":
        return None
    valid = []
    lo, hi = geo["u"]
    for item in lines:
        if item["confidence"] < .90 or not re.fullmatch(r"[A-Z]{2}[0-9]{2}", item["text"]):
            continue
        xy = np.array(item["polygon"])
        x, y = np.rint(xy.mean(axis=0)).astype(int)
        if not (lo <= x <= hi and 2 <= y < depth.shape[0]-2 and 2 <= x < depth.shape[1]-2):
            continue
        patch = depth[y-2:y+3, x-2:x+3]
        if np.all(np.isfinite(patch)) and abs(np.median(patch)-geo["x_m"]) <= .10:
            valid.append(item["text"])
    return valid[0] if len(valid) == 1 else None


def verify():
    manifest = load("manifest.json")
    assert digest("sim/motion.sdf") == manifest["world_sha256"]
    truth = load("truth.json")["images"]
    modes = ["forward", "reverse", "aisle", "reverse-aisle"]
    runs = {k: load(k+".json") for k in modes}
    seq = defaultdict(list)
    table = []
    assert len(truth) == len(manifest["frames"]) == 16
    for stem in ("baseline", "candidate"):
        original, repeat = [load("det/"+p+stem+".json") for p in ("","check-")]
        assert original["labels"] == repeat["labels"] and original["weights"] == repeat["weights"]
        def stable(d):
            return {i["image"]: (i["sha256"], i["boxes"]) for i in d["images"]}
        assert stable(original) == stable(repeat) and set(stable(original)) == set(truth)
        assert all(not i["boxes"] for i in original["images"])
    for f in manifest["frames"]:
        s = f["stem"]
        k = s+".png"
        for ext, folder in ((".png","scenes"),(".npz","lidar"),(".npy","depth")):
            assert digest(folder+"/"+s+ext) == f["sha256"][s+ext]
        t = f["rgb_ns"]
        assert t == f["depth_ns"] == f["lidar_ns"]
        ref = truth[k]
        assert abs(ref["rig"]["source_ns"]-t) < 15_000_000
        seq[f["sequence"]].append((t, ref["rig"]["xyz"][0]))
        if ref["crossing"]:
            assert abs(ref["crossing"]["source_ns"]-t) < 15_000_000
            y = ref["crossing"]["xyz"][1]-18
            assert ref["present"] == (abs(y) < .96)
        dp = np.load("depth/"+s+".npy")
        with np.load("lidar/"+s+".npz") as scan:
            a, r = scan["angles"], scan["ranges"]
        # Independent check of raw horizontal occupancy, without projection or classifier.
        x = r*np.cos(a)
        hit = (x >= .35) & (x <= 3.5) & (np.abs(r*np.sin(a)) <= .5)
        assert bool(np.any(hit)) == ref["present"]
        z = dp[270]
        in_lane = (z >= .35) & (z <= 3.5) & (np.abs((np.arange(len(z))-480)*z/600) <= .5)
        assert bool(in_lane.any()) == ref["present"]
        base = runs["forward"][k]
        g = base["geometry"]
        assert g["state"] == ("occupied" if ref["present"] else "no_support")
        for mode in modes:
            b = runs[mode][k]
            assert b["key"] == f["sha256"][k] and b["observations"] == base["observations"]
            assert b["geometry"]["state"] == g["state"]
            assert b["at_source"]["object_class"] == ("unknown obstruction" if ref["present"] else None)
            assert b["at_source"]["id"] is None
        for bad in ([t,t-1,t], [t,t,t-1], [t,None,t]):
            assert evaluate(dp,r,a,600,bad,t)["state"] == "unverified"
        assert evaluate(dp,r,a,600,[t]*3,t+250000001)["state"] == "unverified"
        assert evaluate(None,r,a,600,[t]*3,t)["state"] == "unverified"
        assert evaluate(dp,None,a,600,[t]*3,t)["state"] == "unverified"
        guard = Freshness()
        assert guard.accept(k,t,1) and not guard.accept(k,t,2)
        assert not guard.current(k,t,250000002)
        raw = base["observations"]["printed_text"]
        code = panel(g, dp, raw)
        assert not code or code == ref["target"]["id"]
        table.append(dict(frame=s, sequence=f["sequence"], source_ns=t, present=ref["present"],
                          geometry=g["state"], support=g.get("support",0), x_m=g.get("x_m"),
                          surface_id=code, target=ref["target"], legacy=base["guess"],
                          aisle=runs["aisle"][k]["guess"]))
    assert len(seq) == 4 and all(len(v)==4 and abs(v[-1][1]-v[0][1]-.96)<.01 for v in seq.values())
    result = dict(source=digest("manifest.json"), frames=table, metrics={})
    for mode in modes:
        values = runs[mode]
        rows = list(map(json.loads, Path(mode+".jsonl").read_text().splitlines()))[1:]
        assert len(rows)==16 and all(r["response"]["done_reason"]=="stop" for r in rows)
        uncached = [r["wall_ms"] for r in rows if not r["response"].get("prompt_eval_cached_count")]
        result["metrics"][mode] = dict(exact=sum(v["guess"]==truth[k]["target"] for k,v in values.items()),
            false_positive=sum(not truth[k]["present"] and v["guess"]["object_class"] is not None for k,v in values.items()),
            missed=sum(truth[k]["present"] and v["guess"]["object_class"] is None for k,v in values.items()),
            late=sum(not v["before_deadline"] for v in values.values()),
            uncached_count=len(uncached), median_ms=round(median(uncached),1),
            vram_mib=round(max(r["gpu"] for r in rows)/2**20,1))
    for first, second in (("forward","reverse"),("aisle","reverse-aisle")):
        assert all(runs[first][k]["guess"]==runs[second][k]["guess"] for k in truth)
    print(result["metrics"])
    print("present, codes, median geometry us:", sum(x["present"] for x in table),
          sum(bool(x["surface_id"]) for x in table), median(v["geometry"]["elapsed_us"] for v in runs["forward"].values()))
    Path("receipt.json").write_text(json.dumps(result, indent=2)+"\n")


if __name__ == "__main__":
    verify()
