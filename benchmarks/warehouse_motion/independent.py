"""Verify object support and suppressed claims directly from raw frozen sensor triples."""
from pathlib import Path
from statistics import median
import json
import numpy as np
from gate import Freshness
from verify import digest, load, panel


def verify_dataset(root, det_path, ocr_path):
    meta = load(root/"manifest.json")
    assert meta["world_sha256"] == digest(root/"sim/motion.sdf")
    truth = load(root/"truth.json")["images"]
    front = load(root/"specialist.json")
    back = load(root/"reverse-specialist.json")
    detections = load(root/det_path)
    ocr = load(root/ocr_path)["images"]
    assert digest(root/"det/static3.py") == detections["script_sha256"]
    boxes = {i["image"]:i for i in detections["images"]}
    records = []
    groups = {}
    for frame in meta["frames"]:
        s = frame["stem"]
        k = s+".png"
        f = front[k]
        g = f["geometry"]
        ref = truth[k]
        t = frame["rgb_ns"]
        assert t == frame["depth_ns"] == frame["lidar_ns"] == f["stamp"]
        assert abs(ref["rig"]["source_ns"]-t)<15000000
        groups.setdefault(frame["sequence"],[]).append(ref["rig"]["xyz"][0])
        if ref["crossing"]:
            assert abs(ref["crossing"]["source_ns"]-t)<15000000
            assert ref["present"] == (abs(ref["crossing"]["xyz"][1]-18)<.96)
        for suffix, folder in ((".png","scenes"),(".npz","lidar"),(".npy","depth")):
            assert digest(root/folder/(s+suffix)) == frame["sha256"][s+suffix]
        assert frame["sha256"][k] == boxes[k]["sha256"] == ocr[k]["sha256"] == f["key"]
        assert f["observations"] == dict(detector=boxes[k]["boxes"], printed_text=ocr[k]["lines"])
        assert f["guess"] == back[k]["guess"] and f["at_source"] == back[k]["at_source"]
        with np.load(root/"lidar"/(s+".npz")) as scan:
            x = np.cos(scan["angles"])*scan["ranges"]
            y = np.sin(scan["angles"])*scan["ranges"]
        depth = np.load(root/"depth"/(s+".npy"))
        z = depth[270]
        inside = (x >= .35) & (x <= 3.5) & (np.abs(y) <= .50)
        inside_d = (z >= .35) & (z <= 3.5) & (np.abs(z*(480-np.arange(960))/600) <= .5)
        assert bool(inside.any()) == bool(inside_d.any()) == ref["present"]
        assert g["state"] == ("occupied" if ref["present"] else "no_support")
        if ref["present"]:
            assert g["support"]>=3 and g["residual_m"] <= .10
        answer = f["at_source"]
        assert answer["object_class"] == back[k]["at_source"]["object_class"]
        if answer["id"]:
            assert answer["id"] == panel(g, depth, ocr[k]["lines"])
        guard = Freshness()
        assert guard.accept(k,t,1)
        # Replay elapsed inference only. A real transport could only add delay.
        eligible = guard.current(k,t,1+int(f["wall_ms"]*1e6))
        assert eligible == f["before_deadline"]
        records.append(dict(frame=s, target=ref["target"], occupied=ref["present"],
                       state=g["state"], support=g.get("support",0), raw=f["guess"],
                       observed=answer, timely=eligible, current_identity=answer["object_class"] if eligible else None))
    assert len(groups)==4 and all(len(v)==4 and abs(v[-1]-v[0]-.96)<.01 for v in groups.values())
    assert len(records)==len(truth)==len(front)==len(back)==16
    metrics = dict(
        occupied=sum(r["occupied"] for r in records),
        raw_false_occupied=sum(not r["occupied"] and r["raw"]["object_class"] is not None for r in records),
        false_occupied=sum(not r["occupied"] and r["observed"]["object_class"] is not None for r in records),
        missed=sum(r["occupied"] and r["observed"]["object_class"] is None for r in records),
        correct_named=sum(r["target"]["object_class"] in ("box","crate") and r["target"]["object_class"] == r["observed"]["object_class"] for r in records),
        wrong_named=sum(r["observed"]["object_class"] in ("box","crate") and r["target"]["object_class"] != r["observed"]["object_class"] for r in records),
        unknown_preserved=sum(r["target"]["object_class"] == r["observed"]["object_class"] == "unknown obstruction" for r in records),
        correct_ids=sum(bool(r["target"]["id"]) and r["target"]["id"] == r["observed"]["id"] for r in records),
        false_ids=sum(bool(r["observed"]["id"]) and r["target"]["id"] != r["observed"]["id"] for r in records),
        before_deadline=sum(r["timely"] for r in records),
        detector_ms=round(median(i["wall_ms"] for i in detections["images"]),2),
        geometry_ms=round(median(f["geometry"]["elapsed_us"] for f in front.values())/1000,3),
        ocr_ms=round(median(i["elapsed_ms"] for i in ocr.values()),1))
    for mode in ("specialist","reverse-specialist"):
        rows = [json.loads(l) for l in (root/(mode+".jsonl")).read_text().splitlines()][1:]
        assert len(rows)==16 and all(r["response"]["done_reason"]=="stop" for r in rows)
        ms = [r["wall_ms"] for r in rows if not r["response"].get("prompt_eval_cached_count")]
        metrics[mode+"_ms"] = round(median(ms),1)
        metrics[mode+"_uncached"] = len(ms)
        metrics[mode+"_gpu_mib"] = round(max(r["gpu"] for r in rows)/2**20,1)
    print(root, metrics)
    return dict(manifest=digest(root/"manifest.json"),world=meta["world_sha256"],
                specialist=detections["script_sha256"], metrics=metrics, records=records)


if __name__ == "__main__":
    results = [verify_dataset(Path("."),"det/specialist3.json","ocr/results.json"),
               verify_dataset(Path("variant"),"det/fresh.json","ocr/fresh.json")]
    assert results[0]["specialist"] == results[1]["specialist"]
    assert results[0]["world"] != results[1]["world"]
    Path("verified.json").write_text(json.dumps(results, indent=2)+"\n")
