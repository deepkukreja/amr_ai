"""Replay the frozen 2B prompt and add a separate, conservative geometric report."""
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter_ns
import numpy as np
from gate import Freshness, evaluate, report

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"warehouse_vision"))
import compare

MODEL = "qwen3.5:2b-q4_K_M"
PIN = "1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def measure(f, intr):
    s = f["stem"]
    dp, lp = f"depth/{s}.npy", f"lidar/{s}.npz"
    d = np.load(dp, allow_pickle=False)
    assert d.shape == (intr["height"], intr["width"])
    with np.load(lp, allow_pickle=False) as scan:
        r, a = scan["ranges"], scan["angles"]
    t = [f[k+"_ns"] for k in ("rgb", "depth", "lidar")]
    start = perf_counter_ns()
    geometry = evaluate(d, r, a, intr["fx"], t, t[0], intr["cx"], intr["cy"])
    geometry["elapsed_us"] = (perf_counter_ns()-start)/1000
    return geometry, [sha(dp), sha(lp)]


def run(prefix, detector, ocr, output):
    manifest = load("manifest.json")
    boxes = {r["image"]: r for r in load(detector)["images"]}
    lines = load(ocr)["images"]
    inputs, metrics = {}, {}
    guards = {}
    for f in manifest["frames"]:
        name = f["stem"]+".png"
        assert name not in inputs
        key = sha("scenes/"+name)
        assert key == boxes[name]["sha256"] == lines[name]["sha256"]
        observations = dict(detector=boxes[name]["boxes"], printed_text=lines[name]["lines"])
        inputs[name] = dict(sha256=key, observations=observations)
        geo, hashes = measure(f, manifest["intrinsics"])
        guard = guards.setdefault(f["sequence"], Freshness())
        assert guard.accept(key, f["rgb_ns"], perf_counter_ns())
        metrics[name] = dict(geometry=geo, sensor_hashes=hashes, observations=observations,
                             stamp=f["rgb_ns"], key=key)
    path = Path(prefix+".jsonl")
    if not path.exists():
        compare.run(MODEL, inputs, path, prefix.startswith("reverse"))
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    assert rows[0]["cold"] and len(rows) == len(metrics)+1
    assert set(metrics) == {r["file"] for r in rows[1:]}
    for r in rows[1:]:
        m = metrics[r["file"]]
        obs = m["observations"]
        prompt = ("Sensor observations: " + json.dumps(obs, sort_keys=True) + "\n" + compare.PROMPT
                  + "Use a basic English color word. Choose a printed ID from the observations or null.")
        assert hashlib.sha256(prompt.encode()).hexdigest() == r["prompt_sha256"]
        assert r["sha256"] == m["key"] and r["digest"] == PIN and not r["cold"]
        assert r["prediction"] == json.loads(r["response"]["message"]["content"])
        checked = report(m["geometry"], r["prediction"], obs["detector"], obs["printed_text"])
        guard = Freshness()
        guard.accept(m["key"], m["stamp"], 1)
        m.update(guess=r["prediction"], at_source=checked, wall_ms=r["wall_ms"],
                 before_deadline=guard.current(m["key"], m["stamp"], 1+int(r["wall_ms"]*1e6)))
    with open(output, "x") as fp:
        json.dump(metrics, fp, indent=2)


if __name__ == "__main__":
    run(*sys.argv[1:])
