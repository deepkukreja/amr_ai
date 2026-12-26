"""Offline challenge of three live captures. No model, speech or simulation launch."""
import hashlib
import json
from pathlib import Path
import sys
import wave
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent/"det"/"fast"))
from track import Tracker, observe

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def check_window(rows,identities,i,end):
    after=next((k for k,y in enumerate(rows) if y["due"]>=end),None)
    if after is None:
        raise ValueError("no observation after completion")
    if after<=i or any(v!=identities[i] for v in identities[i:after+1]):
        raise ValueError("object identity not sustained")
    if any(y["state"]!="occupied" or y["track_id"]!=rows[i]["track_id"] or
           y["label"]!=rows[i]["label"] for y in rows[i:after+1]):
        raise ValueError("track not sustained")
    return after

def crop(path,row):
    u1,u2=row["evidence"]["u"]
    x,y=(u1+u2)//2,row["evidence"]["v"]
    radius=max(90,round(.95*(u2-u1)))
    image=cv2.imread(str(path))
    patch=image[max(0,y-radius):y+radius,max(0,x-radius):x+radius]
    return digest(cv2.imencode(".png",cv2.resize(patch,(224,224),interpolation=cv2.INTER_AREA))[1])

def verify(root):
    data=(root/"receipt.json").read_bytes()
    d=json.loads(data)
    frames=d["frames"]
    assert len(frames)==35 and d["exit"]==d["motion_requests"]==0
    truth=(root/"truth.json").read_bytes()
    poses=json.loads(truth)
    assert len(poses)==35
    rows=[e["row"] for e in frames]
    index={x["stem"]:i for i,x in enumerate(rows)}
    assert len(index)==35
    tracker=Tracker(rows[0]["session"])
    identities=[]
    arrivals=[]
    for i,e in enumerate(frames):
        f,x=e["frame"],e["row"]
        stamp=1000000000+100000000*i
        assert stamp==f["rgb_ns"]==f["depth_ns"]==f["lidar_ns"]==x["source_ns"]
        assert f["acquired"]<=f["began"]<=f["saved"]<=f["observed"]
        assert x["due"]==f["bound"] and 0<=x["age_ms"]<=250
        arrivals.append(x["due"]+round(x["age_ms"]*1e6))
        if i:
            assert arrivals[-2]<arrivals[-1] and rows[i-1]["due"]<x["due"]
        for folder,ext in (("depth",".npy"),("scenes",".png"),("lidar",".npz")):
            path=root/folder/(x["stem"]+ext)
            assert digest(path.read_bytes())==f["sha256"][path.name]
        obs=observe(root,f,dict(width=960,height=540,fx=600,fy=600,cx=480,cy=270),stamp)
        replay=tracker.step(f,*obs)
        for k in ("session","stem","sequence","source_ns","state","track_id","label","continuity"):
            assert replay[k]==x[k],(root.name,i,k,replay[k],x[k])
        if x["state"]=="occupied":
            assert replay["evidence"]["u"]==x["evidence"]["u"]
            assert replay["evidence"]["support"]==x["evidence"]["support"]
        # Derive the unique intersecting body from both poses, without a time switch.
        pose=poses[x["stem"]+".png"]
        box=x["sequence"]=="s4"
        items=pose["crossing"] if box else [pose["crossing"]]
        assert len(items)==(2 if box else 1)
        assert all(abs(p["source_ns"]-stamp)<15000000 for p in [pose["rig"]]+items)
        offsets=[abs(p["xyz"][1]-pose["rig"]["xyz"][1]) for p in items]
        inside=[j for j,v in enumerate(offsets) if v<(.5+(.5 if box else .36))]
        assert len(inside)<=1
        obj=(("HD47","MX82")[inside[0]] if box else "crossing") if inside else None
        assert pose["present"]==bool(obj)
        if box:
            assert pose["target"]["id"]==obj
        identities.append(obj)
    travel=poses[rows[-1]["stem"]+".png"]["rig"]["xyz"][0]-poses[rows[0]["stem"]+".png"]["rig"]["xyz"][0]
    assert 1.06<travel<1.11
    results=[]
    suppressed=[]
    seen=set()
    for r in d["replies"]:
        i=index[r["origin"]]
        x=rows[i]
        obj=identities[i]
        assert obj and crop(root/"scenes"/(x["stem"]+".png"),x)==r["prediction"]["input_sha"]
        if r["status"]!="finished":
            assert not r["chunks"]
            if r["status"]=="lost":
                j=index[r["replacement_seen"]]
                assert obj=="HD47" and identities[j]=="MX82" and None in identities[i:j]
                assert rows[j]["label"]==x["label"] and rows[j]["track_id"]!=x["track_id"]
            else:
                assert r["status"]=="disagreement" and r["prediction"]["label"]!=x["label"]
            suppressed.append(r["status"])
            continue
        assert obj not in seen
        seen.add(obj)
        assert x["label"]==r["prediction"]["label"]==("unknown obstruction" if obj=="crossing" else "box")
        assert r["text"]==("Obstruction." if obj=="crossing" else "Box.")
        audio=root/(r["origin"]+".wav")
        assert digest(audio.read_bytes())==r["sha"]
        with wave.open(str(audio)) as w:
            assert w.getsampwidth()==2 and w.getnchannels()==1 and w.getframerate()==r["rate"]
            pcm=w.readframes(w.getnframes())
        a,b=r["trim"]
        assert 0<=a<b<=len(pcm)//2 and not any(pcm[:2*a]+pcm[2*b:]) and any(pcm[2*a:2*b])
        count=finish=last=0
        for t,stem,age,n in r["chunks"]:
            j=index[stem]
            assert i<j and arrivals[j]<=t and 0<=age==t-rows[j]["due"]<=250000000
            assert t>last and n==min(2*(b-a)-count,2*(r["rate"]//50))
            assert n>0 and n%2==0
            last=t
            count+=n
            finish=max(t,finish)+(n//2*10**9+r["rate"]-1)//r["rate"]
        assert count==2*(b-a)
        end=max(finish,r["end"])
        after=check_window(rows,identities,i,end)
        # Counterfactuals on copies. Neither correction nor extension of captured data.
        swapped=list(identities)
        swapped[after]="other"
        controls=[(rows,swapped,end),(rows[:after],identities[:after],end)]
        if obj=="crossing":
            controls.append((rows,identities,end+200000000))
        for samples,ids,deadline in controls:
            try:
                check_window(samples,ids,i,deadline)
            except ValueError:
                continue
            raise AssertionError("invalid completion accepted")
        results.append(dict(object=obj,track=x["track_id"],blocks=len(r["chunks"]),
            qwen_ms=round(r["prediction"]["ms"],2),onset_ms=round((r["chunks"][0][0]-x["due"])/1e6,2),
            finish_ms=round((end-x["due"])/1e6,2),from_first_presence_ms=round((end-rows[identities.index(obj)]["due"])/1e6,2),
            confirmed_after_ms=round((rows[after]["due"]-end)/1e6,2),confirmation_index=after,
            negative_controls_rejected=len(controls)))
    expected={"joined4":{"HD47","MX82"},"joined1":{"crossing"},"joinedhold4":{"MX82"}}
    assert seen==expected[root.name]
    assert sorted(suppressed)=={"joined4":["disagreement"],"joined1":[],"joinedhold4":["disagreement","lost"]}[root.name]
    return dict(run=root.name,receipt=digest(data),truth=digest(truth),sets=len(index),
                travel_m=round(travel,4),completed=results,silent=suppressed)

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    cv2.setNumThreads(1)
    runs=[verify(Path(sys.argv[1])/name) for name in ("joined4","joined1","joinedhold4")]
    print(json.dumps(runs,indent=2))
