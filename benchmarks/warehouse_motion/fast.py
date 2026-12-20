"""Time resident, device-free replay. Consume a fresh triple and ignore late enrichment."""
import json
from pathlib import Path
from statistics import median
import time
import numpy as np
from gate import Freshness, evaluate
from verify import digest, load


def first_observation(frame, intr, depth, ranges, angles, stream, receipt, now):
    stamps = [frame.get(k+"_ns") for k in ("rgb","depth","lidar")]
    key = frame.get("stem")
    if not key or not stream.accept(key, stamps[0], receipt):
        return "unverified"
    if not intr or any(intr.get(k) != value for k,value in
                       dict(width=960,height=540,fx=600,fy=600,cx=480,cy=270).items()):
        return "unverified"
    if depth is None or depth.shape != (540,960):
        return "unverified"
    result = evaluate(depth, ranges, angles, intr["fx"], stamps, stamps[0], intr["cx"], intr["cy"])
    if not stream.current(key, stamps[0], now()):
        return "unverified"
    return result["state"]


def bench(root):
    meta = load(root/"manifest.json")
    frozen = load(root/"specialist.json")
    ground = load(root/"truth.json")["images"]
    streams = {}
    times, states = [], []
    for frame in meta["frames"]:
        s = frame["stem"]
        intr = meta["intrinsics"]
        assert digest(root/"scenes"/(s+".png")) == frame["sha256"][s+".png"]
        depth = np.load(root/"depth"/(s+".npy"))
        with np.load(root/"lidar"/(s+".npz")) as data:
            ranges, angles = data["ranges"], data["angles"]
        args = (frame, intr, depth, ranges, angles)
        stream = streams.setdefault(frame["sequence"], Freshness())
        start = time.perf_counter_ns()
        state = first_observation(*args, stream, start, time.perf_counter_ns)
        times.append((time.perf_counter_ns()-start)/1e6)
        states.append(state)
        assert state == ("occupied" if ground[s+".png"]["present"] else "no_support")
        ns = int(frozen[s+".png"]["wall_ms"]*1e6)
        assert not stream.current(s, frame["rgb_ns"], start+ns)
        assert first_observation(*args,stream,start+1,time.perf_counter_ns) == "unverified"
        for arg in (1,2,3,4):
            bad = list(args)
            bad[arg] = None
            assert first_observation(*bad,Freshness(),1,lambda:2) == "unverified"
        assert first_observation(*args,Freshness(),1,lambda:250000002) == "unverified"
        for key in ("depth_ns","lidar_ns","rgb_ns"):
            skew = dict(frame)
            skew[key] -= 1
            assert first_observation(skew,*args[1:],Freshness(),1,lambda:2) == "unverified"
    return dict(count=len(times), hits=states.count("occupied"), median_ms=round(median(times),3),
                max_ms=round(max(times),3), fault_cases=9*len(times), late_suppressed=len(times))


if __name__ == "__main__":
    result = [bench(Path(".")),bench(Path("variant"))]
    print(result)
    Path("timing.json").write_text(json.dumps(result,indent=2)+"\n")
