"""Offline baseline, raw tracking and independent ID delivery audit."""
import sys
import json
from pathlib import Path
from collections import defaultdict,Counter
import cv2
import recovery_review as audit
from digit_pose import check
from digit_review import OLD
from clarity_review import times
from unseen_review import sha,load,tracker_pass

PIN="4b0c26cebfde311082eede030c42e7b58f51e93f2b18be8772c4767bc735c8e1"
ZERO_PIN="8ebf5267152096b3f0a4080d2b13aff0012011ba15ffa93a68180b4f0d478059"
NAMES="quadL104 quadL204 quadL004 quadL114 quadL214 quadL014 quadL124 quadL224 quadL134 quadL234 quadLsplit4".split()

def prior(root):
    sys.path.insert(0,str(Path(__file__).resolve().parent/"det"/"fast"))
    from track import Tracker,observe
    output={}
    for name in NAMES[:COUNT]:
        folder=root/name
        tracker=Tracker("baseline")
        crops={}
        for e in load(folder/"receipt.json")["frames"]:
            f=e["frame"]
            obs=observe(folder,f,dict(width=480,height=270,fx=300,fy=300,cx=240,cy=135),f["rgb_ns"],connected_panel=True)
            r=tracker.step(f,*obs)
            assert r["state"]==e["row"]["state"]
            for k in ("support","x_m","u","surfaces"):
                assert r["evidence"].get(k)==e["row"]["evidence"].get(k)
            if r["label"]=="box":
                crops[r["stem"]]=r["evidence"]["roi"]
        output[name]=crops
    return output

def score(root,tracks,old):
    sys.path.insert(0,str(root))
    from read_id import read
    from speech import phrase
    from phonetic_score import decode
    config=load(root/"variants.json")
    assert list(config)==NAMES
    ids=config[NAMES[0]]["ids"]
    if COUNT==10:
        assert config[NAMES[-1]]==config["quadL004"]
        ids=ids+config["quadL114"]["ids"]
        assert len(set(ids))==4
    else:
        assert len(set(ids))==2 and ids[::-1]==config[NAMES[1]]["ids"]
        assert not set(ids)&set("QP00 AX14 PD00 FQ44".split())
    assert sum(x.endswith("00") for x in ids)==2
    assert not set(ids)&(OLD|set("TI17 NN11 UU16 GI00 HI55 HH57 II00 SN58 DT00 GG11 BB00 VM77 NS00 SS00 DD44 VL41".split()))
    for name in NAMES[:COUNT] if COUNT==10 else []:
        order=int(name[-2])
        pair=ids[2*(order%2):2*(order%2)+2]
        assert config[name]["ids"]==(pair[::-1] if order>=2 else pair)
    raw=load(root/"final-decode.json")
    decoded={h:decode(t) or "" for h,t in raw.items()}
    pairs=load(root/"comparison"/"receipt.json")["replies"]
    assert [p["id"] for p in pairs]==ids*2
    refs={}
    for p in pairs:
        assert sha(root/"comparison"/(p["origin"]+".wav"))==p["sha"]
        if p["mode"]:
            assert phrase(p["id"])==p["text"]
            refs[p["id"]]=p["sha"]
        p["transcript"]=raw[p["sha"]]
        p["exact"]=decoded[p["sha"]]==p["id"]
    report=audit.review(root,tracks,decoded,count=COUNT,voice="Microsoft David Desktop",references=refs)
    times(report,root,COUNT)
    report["paired_speech"]=pairs
    report["voice"]="Microsoft David Desktop"
    totals=defaultdict(Counter)
    for r in report["runs"]:
        name=r["name"]
        folder=root/name
        r["view"]=check(folder,config[name])
        r["simulator_exit"]=load(folder/"shutdown.json")["returncode"]
        receipt=load(folder/"receipt.json")
        truth=load(folder/"truth.json")
        rows={e["row"]["stem"]:e["row"] for e in receipt["frames"]}
        windows=defaultdict(Counter)
        for stem,row in rows.items():
            key=truth[stem+".png"]["target"]["id"]
            if not key:
                assert not row.get("printed")
                continue
            c=windows[key]
            c["crops"]+=int(row["label"]=="box")
            if name not in old:continue
            roi=old[name].get(stem)
            base=None
            if roi:
                im=cv2.imread(str(folder/"scenes"/(stem+".png")))
                base,conf=read(im,roi)
                if conf<.95:base=None
            c["prior_crops"]+=int(bool(roi))
            c["prior_correct"]+=int(base==key)
            c["prior_wrong"]+=int(bool(base) and base!=key)
            c["gained"]+=int(row.get("printed")==key and base!=key)
            c["lost"]+=int(row.get("printed")!=key and base==key)
        seen={}
        for event,job in zip(r["replies"],receipt["replies"],strict=True):
            row=rows[event["origin"]]
            key=event["expected"]
            if event["blocks"]:
                assert key==event["read"] and not event.get("wrong_id_audio")
                assert key not in seen
                seen[key]=row["track_id"]
                assert job["first_write"]==["started",*job["chunks"][0][:2]]
                windows[key]["partial"]+=int(event["status"]!="finished")
                if event["status"]=="finished":
                    ref=next(p for p in pairs if p["mode"] and p["id"]==key)
                    event["exact_reference"]=ref["trim"]==job["trim"] and ref["sha"]==job["sha"]
                    assert job["sha"] in raw
                    if not event["exact_reference"]:
                        windows[key]["reference_mismatch"]+=1
            if event["status"]=="guard_duplicate":
                kind,t,k=job["first_write"]
                latest=rows[k]
                assert kind=="duplicate" and not job["chunks"] and key in seen
                assert key==event["read"]==latest["printed"]==truth[k+".png"]["target"]["id"]
                assert row["track_id"]==latest["track_id"]!=seen[key]
                assert latest["source_ns"]>row["source_ns"] and 0<=t-latest["due"]<=250000000
                windows[key]["vetoes"]+=1
            if "transcript" in event:
                event.update(decoded=event["transcript"],transcript=raw[event["audio_sha"]])
        for t in r["targets"]:
            key=t["id"]
            t.update(windows[key])
            if t.get("reference_mismatch"):
                t["passed"]=False
            assert t["starts"]<=1
            if name not in NAMES[:COUNT]: continue
            for bucket in ("all",str(r["view"]["yaw_deg"])+"deg",key,"00" if key.endswith("00") else "other"):
                totals[bucket].update({k:int(v) for k,v in t.items() if k not in ("id","held")})
                totals[bucket]["encounters"]+=1
    report["groups"]=totals
    report["summary"]["transcript_and_timing"]=totals["all"]["passed"]
    report["scope"]="Gazebo and file-only speech"
    if COUNT==10: report["control_vetoes"]=sum(t.get("vetoes",0) for t in report["runs"][-1]["targets"])
    return report

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Enable assertions")
    root=Path(sys.argv[2]).resolve()
    COUNT=10
    if root.name=="zeros":
        PIN=ZERO_PIN
        COUNT=2
        NAMES=["quadZ14","quadZ24"]
    audit.PIN=PIN
    audit.NAMES=NAMES
    audit.validate_sources(root)
    if sys.argv[1]=="track":out=tracker_pass(root,NAMES,local_tracker=True)
    elif sys.argv[1]=="prior":out=prior(root)
    elif sys.argv[1]=="score":out=score(root,load(Path(sys.argv[3])),load(Path(sys.argv[4])))
    else: raise ValueError("track, prior or score")
    print(json.dumps(out,indent=2))
