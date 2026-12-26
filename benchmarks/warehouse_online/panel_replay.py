"""Reconstruct the same recorded streams with optional connected association."""
from pathlib import Path
import json
import sys
import numpy as np

def replay(base,names):
    sys.path.insert(0,str(Path(__file__).resolve().parent/"det"/"fast"))
    from track import Tracker,observe
    from panel import contact_span
    fixture=dict(surfaces=1,support=8,v=5,u=[10,19],x_m=2)
    z=np.full((11,40),2.)
    assert contact_span(z,fixture)==(0,39)
    for override in (dict(surfaces=2),dict(ambiguous=True),dict(support=2)):
        assert contact_span(z,dict(fixture,**override)) is None
    z[:,14]=np.nan
    assert contact_span(z,fixture) is None
    z[:,14:]=3
    assert contact_span(z,fixture) is None
    result={}
    for name in names:
        folder=base/name
        data=json.loads((folder/"receipt.json").read_bytes())
        tracker=Tracker(data["frames"][0]["row"]["session"])
        records=[]
        for e in data["frames"]:
            f,x=e["frame"],e["row"]
            w,h=np.load(folder/"depth"/(f["stem"]+".npy"),mmap_mode="r").shape[::-1]
            k=dict(width=w,height=h,fx=w/1.6,fy=w/1.6,cx=w/2,cy=h/2)
            obs=observe(folder,f,k,f["rgb_ns"],connected_panel=True)
            y=tracker.step(f,*obs)
            if name.startswith("quadFace"):
                assert all(y[key]==x[key] for key in ("label","track_id","continuity","stem","state"))
                assert y["evidence"].get("roi")==x["evidence"].get("roi")
            assert y["state"]==x["state"]
            for key in ("support","x_m","u","surfaces"):
                assert y["evidence"].get(key)==x["evidence"].get(key)
            records.append(dict(stem=y["stem"],track=y["track_id"],label=y["label"],roi=y["evidence"].get("roi")))
        result[name]=records
    return result

def score(base,records):
    sys.path.insert(0,str(base.resolve()))
    from read_id import read,cv2
    out=[]
    for name,rows in records.items():
        folder=base/name
        data=json.loads((folder/"receipt.json").read_bytes())
        truth=json.loads((folder/"truth.json").read_bytes())
        scores=[]
        changes=[]
        tracks={}
        old_count=0
        for old,r in zip(data["frames"],rows,strict=True):
            x=old["row"]
            s=r["stem"]
            assert x["stem"]==s
            target=truth[s+".png"]["target"]["id"]
            if x.get("printed"):
                old_count+=1
            if r["label"]!="box":
                assert not x.get("printed")
                continue
            label,conf=read(cv2.imread(str(folder/"scenes"/(s+".png"))),r["roi"])
            assert target and label==target and conf>=.95 and r["track"]
            assert tracks.setdefault(label,r["track"])==r["track"]
            scores.append(conf)
            if not x.get("printed"):
                changes.append(dict(stem=s,id=label,minimum_character_score=round(conf,6)))
        assert len(set(tracks.values()))==len(tracks)==2
        assert not rows[15]["track"]
        out.append(dict(name=name,original_reads=old_count,new_reads=len(scores),
                        lowest=round(min(scores),6),extra=changes))
    return out

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    base=Path(sys.argv[2])
    if sys.argv[1]=="replay":
        result=replay(base,sys.argv[3:])
    else:
        result=score(base,json.loads(Path(sys.argv[3]).read_bytes()))
    print(json.dumps(result,indent=2))
