"""Counterbalanced evaluation only. Nothing here supplies inputs to the live reader."""
from pathlib import Path
import sys
import json
import re
from collections import Counter, defaultdict
import cv2
from digit_pose import check
from unseen_review import load, sha, tracker_pass
from compare_recovery import module
import recovery_review as audit
from clarity_review import times
from repeat_review import OLD

PIN="1f258106e76010ea3eac0be02d9be14e5ada898aba0a7712ca5638f56ba9f253"
NAMES=tuple(f"quadD{i}{j}4" for i in range(3) for j in range(4))

def evaluate(root,tracks):
    sys.path.insert(0,str(root))
    from read_id import digits,read
    from speech import phrase
    from phonetic_score import decode
    from matplotlib import get_data_path
    baseline=module(root.parent/"adaptive"/"read_id.py")
    cfg=load(root/"variants.json")
    assert tuple(cfg)==NAMES
    ids=cfg[NAMES[0]]["ids"]+cfg[NAMES[1]]["ids"]
    assert len(set(ids))==4 and not set(ids)&(OLD|set("TI17 NN11 UU16 GI00 HI55 HH57 II00 SN58 DT00 GG11 BB00 VM77".split()))
    assert sum(x.endswith("00") for x in ids)==2
    raw=load(root/"final-decode.json")
    decoded={h:decode(t) or "" for h,t in raw.items()}
    refs={}
    comparison=load(root/"comparison"/"receipt.json")["replies"]
    for c in comparison:
        assert phrase(c["id"])==c["text"]
        assert c["sha"]==sha(root/"comparison"/(c["origin"]+".wav"))
        if c["mode"]:
            refs[c["id"]]=c["sha"]
    assert set(refs)==set(ids)
    result=audit.review(root,tracks,decoded,count=12,voice="Microsoft David Desktop",references=refs)
    result["template_font_sha"]=sha(Path(get_data_path())/"fonts/ttf/DejaVuSans-Bold.ttf")
    times(result,root,12)
    totals=defaultdict(Counter)
    for run in result["runs"]:
        n=run["name"]
        folder=root/n
        case=cfg[n]
        pose=check(folder,case)
        run["poses"]=pose
        run["simulator_exit"]=load(folder/"shutdown.json")["returncode"]
        d=load(folder/"receipt.json")
        truth=load(folder/"truth.json")
        tracks_at_start=defaultdict(list)
        by_stem={e["row"]["stem"]:e["row"] for e in d["frames"]}
        prev=[Counter(),Counter()]
        for e in d["frames"]:
            r=e["row"]
            if r["label"]!="box": continue
            fname=r["stem"]+".png"
            target=truth[fname]["target"]["id"]
            image=cv2.imread(str(folder/"scenes"/fname))
            roi=r["evidence"]["roi"]
            pair,confidence=digits(image,roi)
            assert not pair or (confidence>=.95 and re.fullmatch("[0-9]{2}",pair))
            old,prob=baseline.read(image,roi)
            if old: assert prob>=.95
            new=r.get("printed")
            assert not (pair and new) or pair==new[2:]
            if target is None:
                assert not new
                continue
            counts=prev[case["ids"].index(target)]
            counts["crops"]+=1
            for key,val,expect in (("suffix",pair,target[2:]),("prior",old,target)):
                counts[key+"_ok"]+=int(val==expect)
                counts[key+"_wrong"]+=int(bool(val) and val!=expect)
            counts["gained"]+=int(new==target and old!=target)
            counts["lost"]+=int(old==target and new!=target)
            x,y,X,Y=roi
            for l,h in ((x,X),((x+X)//2,X),(x,(x+X)//2)):
                masked=image.copy()
                masked[y:Y,l:h]=128
                counts["masked"]+=1
                counts["mask_digit_accepts"]+=int(bool(digits(masked,roi)[0]))
        for r,event in zip(d["replies"],run["replies"],strict=True):
            if event["blocks"]:
                tracks_at_start[event["expected"]].append(by_stem[r["origin"]]["track_id"])
            if event["expected"]!=event["read"] or event.get("wrong_id_audio"):
                event["unsafe_identity"]=True
            if "transcript" in event:
                event.update(decoded=event["transcript"],transcript=raw[event["audio_sha"]])
        for k,t in enumerate(run["targets"]):
            assert t["id"]==case["ids"][k]
            started=tracks_at_start[t["id"]]
            assert len(started)==t["starts"]
            t["multiple_starts"]=len(started)>1
            t["start_tracks"]=len(set(started))
            t["interrupted"]=sum(e["expected"]==t["id"] and bool(e["blocks"]) and
                                 e["status"]!="finished" for e in run["replies"])
            t["incorrect_audio"]=sum(e["expected"]==t["id"] and bool(e["blocks"]) and
                                    e.get("unsafe_identity",False) for e in run["replies"])
            if t["incorrect_audio"]: t["passed"]=False
            t.update(prev[k])
            values={key:int(v) for key,v in t.items() if key not in ("id","held")}
            values["opportunities"]=1
            for bucket in ("all",t["id"],"first" if k==0 else "second",str(pose["yaw_deg"])+"deg",
                           "00" if t["id"].endswith("00") else "other"):
                totals[bucket].update(values)
    result["counts_by_group"]=totals
    assert totals["all"]["opportunities"]==24
    result["file_only"]=[dict(id=k,transcript=raw[h],exact=decoded[h]==k) for k,h in refs.items()]
    return result

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    root=Path(sys.argv[2]).resolve()
    audit.NAMES=NAMES
    audit.PIN=PIN
    audit.validate_sources(root)
    if sys.argv[1]=="track":
        result=tracker_pass(root,NAMES)
    elif sys.argv[1]=="score":
        result=evaluate(root,load(Path(sys.argv[3])))
    else: raise ValueError("track or score")
    print(json.dumps(result,indent=2))
