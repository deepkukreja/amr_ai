"""Compare two full tracking and ID pipelines on identical saved sensor bytes."""
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
import hashlib
import json
import re
import sys

import cv2
from glyph_review import NAMES, module
from unseen_review import load, sha, tracker_pass
import onset_review as audit


def verify(root):
    clear = root.name in ("clear_blind","clear_base")
    pins = load(Path(__file__).with_name("clear-pins.json" if clear else "steady-pins.json"))
    if root.name=="clear_base":
        old=load(Path(__file__).with_name("steady-pins.json"))
        pins={k:(v if k in ("producer.py","variants.json") else old[k]) for k,v in pins.items()}
    for filename, digest in pins.items():
        data = (root/filename).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == digest, filename
    assert pins["variants.json"] == ("5d8d208424acfc967da8f555a8f3600c1a2c78d072e81aa3b272f9e56ba4c070" if clear else
                                     "89dadf07cb17a18a48c46e81233faa33c2e22037db7840a86e348720b832f557")
    config = load(root/"variants.json")
    assert list(config) == NAMES
    assert all(re.fullmatch("[A-Z]{2}00",x) for x in config[NAMES[0]]["ids"])
    audit.NAMES, audit.PIN = NAMES, pins["variants.json"]


def replay(source, reader, names):
    # Call separately for each tracker to avoid Python's module cache.
    sys.path.insert(0, str(reader))
    sys.path.insert(1, str(Path(__file__).resolve().parent/"det"/"fast"))
    from track import Tracker, observe
    out = {}
    for name in names:
        folder = source/name
        d = load(folder/"receipt.json")
        tracker = Tracker("replay")
        samples = []
        for e in d["frames"]:
            f = e["frame"]
            obs = observe(folder,f,dict(width=480,height=270,fx=300,fy=300,cx=240,cy=135),
                          f["rgb_ns"],connected_panel=True)
            row = tracker.step(f,*obs)
            assert row["state"] == e["row"]["state"]
            for field in ("support","x_m","u","surfaces"):
                assert row["evidence"].get(field)==e["row"]["evidence"].get(field)
            roi = row["evidence"]["roi"] if row["label"]=="box" else None
            samples.append([row["stem"],row["track_id"],roi])
        assert len(samples)==35
        out[name] = {"receipt":sha(folder/"receipt.json"),"samples":samples}
    return out


def compare(source, reader, replayed, development):
    model = module(reader)
    out = defaultdict(Counter)
    for name,d in replayed.items():
        folder = source/name
        assert d["receipt"] == sha(folder/"receipt.json")
        truth = load(folder/"truth.json")
        series = []
        by_track = defaultdict(set)
        for e,(stem,track,roi) in zip(load(folder/"receipt.json")["frames"],d["samples"],strict=True):
            row = e["row"]
            assert row["stem"] == stem
            key = stem+".png"
            text = None
            if roi:
                path = folder/"scenes"/key
                assert sha(path) == e["frame"]["sha256"][key]
                result,conf = model.read(cv2.imread(str(path)),roi)
                if conf>=.95 and re.fullmatch("[A-Z]{2}[0-9]{2}",result):
                    text = result
            code = truth[key]["target"]["id"]
            pairs = [(row["track_id"], row.get("printed")), (track,text)]
            if not development:
                pairs.reverse()
            if code is None:
                assert not any(t for _,t in pairs)
                assert not any(k for k,_ in pairs)
                continue
            old,new = pairs
            for i,(tid,_) in enumerate(pairs):
                if tid:
                    by_track[(i,tid)].add(code)
            out[code].update(present=1,old=int(old[1]==code),new=int(new[1]==code),
                             lost=int(old[1]==code and new[1]!=code),
                             wrong=int(bool(new[1]) and new[1]!=code))
            series.append((code,pairs))
        assert all(len(v)==1 for v in by_track.values())
        for code,items in groupby(series,lambda x:x[0]):
            rows=list(items)
            for j,label in enumerate(("old","new")):
                tracks=[p[j][0] if p[j][1]==code else None for _,p in rows]
                lengths=[len(list(g)) for t,g in groupby(tracks) if t]
                out[code][label+"_longest_sum"]+=max(lengths,default=0)
                out[code][label+"_segments"]+=len(lengths)
                out[code][label+"_interruptions"]+=max(len(lengths)-1,0)
            out[code]["encounters"]+=1
    return dict(counts=out,receipts={k:v["receipt"] for k,v in replayed.items()})


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    op = sys.argv[1]
    root = Path(sys.argv[2]).resolve()
    verify(root)
    old = root.parent/("steady_blind" if root.name=="clear_blind" else "glyph_blind")
    if op=="repeat-track":
        result=tracker_pass(root,["quadN54"],local_tracker=True)
    elif op=="repeat-score":
        result=audit.score(root,load(Path(sys.argv[3])),load(Path(sys.argv[4])))
    elif op=="track":
        result=tracker_pass(root,NAMES,local_tracker=True)
    elif op=="prior":
        result=replay(root,old,NAMES[:6])
    elif op=="development":
        result={n:replay(root.parent/n,root,[x.replace("quadN",prefix) for x in NAMES[:6]])
                for n,prefix in (("onset","quadM"),("glyph_blind","quadN"))}
    elif op=="regress":
        result={n:compare(root.parent/n,root,records,True)
                for n,records in load(Path(sys.argv[3])).items()}
    elif op=="score":
        result=audit.score(root,load(Path(sys.argv[3])),load(Path(sys.argv[4])))
        if root.name!="clear_base":
            result["paired"]=compare(root,old,load(Path(sys.argv[5])),False)
            assert sum(x["new"] for x in result["paired"]["counts"].values())==result["summary"]["reads"]
        for run in result["runs"]:
            d=load(root/run["name"]/"receipt.json")
            rows={e["row"]["stem"]:e["row"] for e in d["frames"]}
            if root.name=="clear_blind":
                startup=d["frames"][0]["frame"]["startup_ns"]
                prime=startup["prime"]
                assert startup["marker"]<=prime["finished_ns"]
                assert prime["query"]["input_sha"]!=d["warm"]["input_sha"]
                assert all(prime["query"]["input_sha"]!=j["prediction"]["input_sha"] for j in d["replies"])
                run["prime_ms"]=round(prime["query"]["ms"],2)
                submits=[e["frame"]["speech_submit_ns"] for e in d["frames"] if "speech_submit_ns" in e["frame"]]
                if submits:
                    run["prime_lead_ms"]=round((min(submits)-prime["finished_ns"])/1e6,2)
            started={}
            for reply in d["replies"]:
                origin=rows[reply["origin"]]
                code=origin["printed"]
                if reply["chunks"]:
                    assert code not in started
                    started[code]=origin["track_id"]
                if reply["status"]=="guard_duplicate":
                    status,t,stem=reply["first_write"]
                    latest=rows[stem]
                    assert not reply["chunks"] and status=="duplicate"
                    assert code==latest["printed"] and started[code]!=latest["track_id"]==origin["track_id"]
                    assert 0<=t-latest["due"]<=250000000
            run["zero_motion"]=d["motion_requests"]==0
    else:
        raise ValueError(op)
    print(json.dumps(result,indent=2))
