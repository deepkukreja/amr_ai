"""Independent checks on raw receipts. Do not import inference or speech code."""
from collections import defaultdict
from pathlib import Path
import json
import hashlib
import statistics
import sys
import wave
from profiles import summarize


def read(p):
    return json.loads(Path(p).read_bytes())


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stable(p):
    return [{k:v for k,v in f.items() if k!="wall_ms"} for f in read(p)["frames"]]


def audit(folder, frames, truth, controlled=False):
    results = {}
    for p in sorted(folder.glob("*.json")):
        item = read(p)
        name = item["name"]
        origin = item["origin"]
        obs = item["arrivals"]
        index = item["index"]
        start = obs[index]["at"]
        assert origin["stem"] == obs[index]["stem"]
        assert origin["track_id"] == frames[origin["stem"]]["track_id"]
        query = item["query"]
        entry = dict(outcome=item["result"], query_ms=round(query["ms"],1),
                     cache=query["cached"], class_guess=query["label"], sequence=origin["sequence"])
        results[name] = entry
        if item["result"]=="disagreement":
            assert query["label"] != origin["label"] and "receipt" not in item
            continue
        r = item["receipt"]
        assert r["motion_requests"]==0 and r["origin"]==origin and r["start_ns"]>=item["end"]
        assert r["reason"]==item["result"] and r["submitted"]==(r["reason"]=="accepted")
        if not r["submitted"]:
            assert r["sink"]=="suppressed" and name not in ("warm","crate")
            continue
        assert controlled or name in ("crate","warm","repeat","newcrate","generic")
        latest = r["latest"]
        end = r["dispatch_ns"]
        fresh = (end-r["receipt_ns"])/1e6+latest["age_ms"]
        assert 0<=fresh<=250 and abs(fresh-r["age_ms"])<.001
        assert r["start_ns"] < r["receipt_ns"] <= end and latest["source_ns"] > origin["source_ns"]
        assert item["duplicate"]=="duplicate" and r["sink"]=="os.devnull"
        assert latest["label"]==origin["label"]==query["label"]
        assert r["text"]=={"crate":"I see a crate in the aisle.","box":"I see a box in the aisle.",
                           "unknown obstruction":"I see an obstruction in the aisle."}[latest["label"]]
        last_index = next(i for i,f in enumerate(obs) if f["stem"]==latest["stem"])
        history = obs[index:last_index+1]
        ids=set()
        for step in history:
            frame = frames[step["stem"]]
            target = truth[step["stem"]+".png"]["target"]
            ids.add(target["identity"])
            assert frame["track_id"] == origin["track_id"] and frame["state"]=="occupied"
            assert frame["session"]==origin["session"] and frame["label"]==origin["label"]
            assert target["object_class"]==frame["label"]
        assert len(ids)==1 and None not in ids
        assert all(0 < b["at"]-a["at"] <= 250000000 for a,b in zip(history,history[1:]))
        path=folder/name/r["wav"]
        assert sha(path)==r["wav_sha256"]
        with wave.open(str(path)) as w:
            pcm=w.readframes(w.getnframes())
        assert len(pcm)==r["bytes"] and any(pcm) and hashlib.sha256(pcm).hexdigest()==r["pcm_sha256"]
        entry.update(dispatch_ms=round((end-start)/1e6,1), age_ms=round(fresh,1),
                     updates=last_index-index, bytes=len(pcm), pcm_sha256=r["pcm_sha256"])
    if controlled:
        assert set(results)=={"standard0","warm1","warm2","standard3"}
        assert all(r["outcome"]=="accepted" and r["cache"]==0 for r in results.values())
        assert len({read(f)["query"]["input_sha"] for f in folder.glob("*.json")})==1
    else:
        assert len(results)==14
        assert all(results[k]["outcome"]!="accepted" for k in
                   ("swap","cleared","clear","uncertain","relabeled","changed","late","frozen","second"))
    return results


if __name__=="__main__":
    rows=stable("independent.json")
    assert rows==stable("det/tracks.json")==stable("det/repeat.json")
    frames={f["stem"]:f for f in rows}
    truth=read("truth.json")["images"]
    assert len(rows)==len(frames)==len(truth)==155
    groups=defaultdict(set)
    named=0
    for f in rows:
        ref=truth[f["stem"]+".png"]
        assert f["session"]==sha("manifest.json")
        assert bool(f["track_id"])==ref["present"]==(f["state"]=="occupied")
        if f["track_id"]:
            groups[f["track_id"]].add(ref["target"]["identity"])
        if f["label"] in ("box","crate"):
            assert f["label"]==ref["target"]["object_class"]
            named+=1
    assert all(len(v)==1 and None not in v for v in groups.values())
    summary=dict(manifest=sha("manifest.json"), tracks=len(groups), named=named,
                 occupied=sum(bool(f["track_id"]) for f in rows),
                 paired=summarize(["sample.jsonl","sample2.jsonl"],truth),
                 controlled=audit(Path(sys.argv[3]),frames,truth,True),
                 runs=[audit(Path(f),frames,truth) for f in sys.argv[1:3]])
    assert len(summary["runs"])==2
    print(summary["paired"])
    for run in summary["runs"]:
        print({n:(v["outcome"],v.get("dispatch_ms"),v.get("age_ms")) for n,v in run.items()})
    Path("results.json").write_text(json.dumps(summary,indent=2)+"\n")
