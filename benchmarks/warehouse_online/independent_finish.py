"""Offline challenge of single or four-camera captures. No model or simulator launch."""
import hashlib
import json
from pathlib import Path
import sys
import wave
import math
import xml.etree.ElementTree as ET
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent/"det"/"fast"))
from track import Tracker, observe

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def check_bound(f,stamp):
    channels={"left","right","rear"}
    if set(f["views"])!=channels or set(f["bounds"])!=channels|{"image","depth_image","scan"}:
        raise ValueError("incomplete set")
    if any(v["source_ns"]!=stamp for v in f["views"].values()):
        raise ValueError("unsynchronized")
    if f["bound"]!=min(f["bounds"].values()):
        raise ValueError("late age origin")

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
    quad=root.name.startswith("quad")
    sizes=set()
    view_hashes={v:set() for v in ("left","right","rear")}
    spreads=[]
    data=(root/"receipt.json").read_bytes()
    d=json.loads(data)
    frames=d["frames"]
    assert len(frames)==35 and d["exit"]==d["motion_requests"]==0
    truth=(root/"truth.json").read_bytes()
    poses=json.loads(truth)
    assert len(poses)==35
    rows=[e["row"] for e in frames]
    if quad:
        sdf=(root/"sim"/"motion.sdf").read_bytes()
        rig="rig"+rows[0]["sequence"][1:]
        sensors={s.get("name"):s for s in ET.fromstring(sdf).findall(f".//model[@name='{rig}']/link/sensor")}
        assert set(sensors)=={"rgbd","scan",*view_hashes}
        assert all(float(s.findtext("update_rate"))==10 for s in sensors.values())
        def dimensions(s):
            return tuple(int(sensors[s].findtext("camera/image/"+dim)) for dim in ("width","height"))
        aux=dimensions("left")
        assert all(dimensions(side)==aux for side in view_hashes)
        assert abs(math.tan(float(sensors["rgbd"].findtext("camera/horizontal_fov"))/2)-.8)<1e-6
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
        assert x["due"]==f["bound"] and 0<=x["age_ms"] and (quad or x["age_ms"]<=250)
        if quad:
            check_bound(f,stamp)
            stamps=f["bounds"]
            assert min(stamps.values())==x["due"]>0
            assert max(stamps.values())<=x["due"]+round(x["age_ms"]*1e6)
            spreads.append((max(stamps.values())-min(stamps.values()))/1e6)
            for side,unique in view_hashes.items():
                raw=(root/side/(x["stem"]+".rgb")).read_bytes()
                assert f["views"][side]["source_ns"]==stamp and len(raw)==aux[0]*aux[1]*3
                assert digest(raw)==f["views"][side]["sha256"]
                unique.add(digest(raw))
        arrivals.append(x["due"]+round(x["age_ms"]*1e6))
        if i:
            assert arrivals[-2]<arrivals[-1] and rows[i-1]["due"]<x["due"]
        for folder,ext in (("depth",".npy"),("scenes",".png"),("lidar",".npz")):
            path=root/folder/(x["stem"]+ext)
            assert digest(path.read_bytes())==f["sha256"][path.name]
        height,width=np.load(root/"depth"/(x["stem"]+".npy"),mmap_mode="r").shape
        sizes.add((width,height))
        assert (width,height)==(dimensions("rgbd") if quad else (960,540))
        obs=observe(root,f,dict(width=width,height=height,fx=width/1.6,fy=width/1.6,cx=width/2,cy=height/2),stamp)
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
    interrupted=[]
    for r in d["replies"]:
        i=index[r["origin"]]
        x=rows[i]
        obj=identities[i]
        assert obj and crop(root/"scenes"/(x["stem"]+".png"),x)==r["prediction"]["input_sha"]
        if r["status"]!="finished":
            if r["chunks"]:
                assert quad and r["status"] in ("lost","expired")
                assert digest((root/(r["origin"]+".wav")).read_bytes())==r["sha"]
                for t,key,age,n in r["chunks"]:
                    k=index[key]
                    assert i<k and arrivals[k]<=t and 0<=age==t-rows[k]["due"]<=250000000
                    assert rows[k]["track_id"]==x["track_id"] and identities[k]==obj
                    assert 0<n<=2*(r["rate"]//50)
                interrupted.append(dict(object=obj,status=r["status"],blocks=len(r["chunks"]),
                                        sent_ms=round(sum(c[3] for c in r["chunks"])*500/r["rate"],2)))
                continue
            if r["status"]=="lost" and "replacement_seen" in r:
                j=index[r["replacement_seen"]]
                assert obj=="HD47" and identities[j]=="MX82" and None in identities[i:j]
                assert rows[j]["label"]==x["label"] and rows[j]["track_id"]!=x["track_id"]
            elif r["status"]=="disagreement":
                assert r["status"]=="disagreement" and r["prediction"]["label"]!=x["label"]
            else:
                assert quad and r["status"] in ("expired","lost")
            suppressed.append(r["status"])
            continue
        assert obj not in seen
        seen.add(obj)
        assert x["label"]==("unknown obstruction" if obj=="crossing" else "box")
        if x["label"]!=r["prediction"]["label"]:
            assert quad and obj=="crossing" and len(r["generic_support"])==4
            support=[index[key] for key in r["generic_support"]]
            assert support==list(range(support[0],support[0]+4))
            for k in support:
                y=rows[k]
                assert arrivals[k]<=r["chunks"][0][0] and y["track_id"]==x["track_id"]
                assert identities[k]==obj and y["state"]=="occupied" and y["label"]==x["label"]
                assert y["evidence"]["surfaces"]==1 and y["evidence"]["support"]>=3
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
            assert rows[j]["track_id"]==x["track_id"] and rows[j]["label"]==x["label"]
            assert identities[j]==obj
            assert t>last and n==min(2*(b-a)-count,2*(r["rate"]//50))
            assert n>0 and n%2==0
            last=t
            count+=n
            finish=max(t,finish)+(n//2*10**9+r["rate"]-1)//r["rate"]
        assert count==2*(b-a)
        end=max(finish,r["end"])
        if quad and root.name.startswith("quadD"):
            last_consumed=max(k for k,t in enumerate(arrivals) if t<=r["end"])
            assert rows[last_consumed]["stem"]==r["final_stem"]
        try:
            after=check_window(rows,identities,i,end)
        except ValueError as exc:
            if not quad:
                raise
            results.append(dict(object=obj,failed=str(exc),finish_ms=round((end-x["due"])/1e6,2)))
            continue
        final=max(k for k,t in enumerate(arrivals) if t<=end)
        assert all(arrivals[k]-rows[k-1]["due"]<=250000000 for k in range(i+1,final+1))
        assert end-rows[final]["due"]<=250000000
        # Counterfactuals on copies. Neither correction nor extension of captured data.
        swapped=list(identities)
        swapped[after]="other"
        controls=[(rows,swapped,end),(rows[:after],identities[:after],end)]
        if obj=="crossing":
            controls.append((rows,identities,max(end+200000000,rows[24]["due"])))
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
    if quad:
        assert len(sizes)==1
        f=frames[0]["frame"]
        stale=dict(f["views"],rear=dict(f["views"]["rear"],source_ns=0))
        for bad in (dict(f,views=stale),dict(f,views={}),dict(f,bound=f["bound"]+1)):
            try:
                check_bound(bad,f["rgb_ns"])
            except ValueError:
                continue
            raise AssertionError("invalid camera timing accepted")
        required={"crossing"} if root.name.endswith("1") else {"MX82"} if "hold" in root.name else {"HD47","MX82"}
        gaps=[(arrivals[k]-rows[k-1]["due"])/1e6 for k in range(1,len(rows))]
        passed=(not interrupted and seen==required and all("failed" not in result for result in results)
                and max(y["age_ms"] for y in rows)<=250
                and not any(v>250 for v in gaps)
                and all(len(h)==len(rows) for h in view_hashes.values())
                and ("hold" not in root.name or any("replacement_seen" in r and r["status"]=="lost" for r in d["replies"])))
        return dict(run=root.name,receipt=digest(data),truth=digest(truth),sets=len(index),passed=passed,
                    front_size=next(iter(sizes)),aux_size=aux,sdf=digest(sdf),distinct_views={s:len(h) for s,h in view_hashes.items()},
                    travel_m=round(travel,4),wall_hz=round(34e9/(rows[-1]["due"]-rows[0]["due"]),2),
                    peak_bound_spread_ms=round(max(spreads),2),peak_age_ms=round(max(y["age_ms"] for y in rows),3),
                    median_age_ms=round(float(np.median([y["age_ms"] for y in rows])),2),timing_negatives=3,
                    gaps_over_250_ms=sum(v>250 for v in gaps),finished=results,interrupted=interrupted,silent=suppressed,
                    queries=[dict(guess=r["prediction"]["label"],ms=round(r["prediction"]["ms"],2),
                                  generic_frames=len(r.get("generic_support",[]))) for r in d["replies"]])
    expected={"joined4":{"HD47","MX82"},"joined1":{"crossing"},"joinedhold4":{"MX82"}}
    assert seen==expected[root.name]
    assert sorted(suppressed)=={"joined4":["disagreement"],"joined1":[],"joinedhold4":["disagreement","lost"]}[root.name]
    return dict(run=root.name,receipt=digest(data),truth=digest(truth),sets=len(index),
                travel_m=round(travel,4),completed=results,silent=suppressed)

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    cv2.setNumThreads(1)
    names=sys.argv[2:] or ("joined4","joined1","joinedhold4")
    runs=[verify(Path(sys.argv[1])/name) for name in names]
    if set(names)>={"quadD4","quadD1","quadDhold4"}:
        assert all(r["passed"] for r in runs if r["run"].startswith("quadD"))
        published=json.loads((Path(sys.argv[1])/"quad-results.json").read_bytes())
        for trial in published:
            result=next(r for r in runs if r["run"]==trial["run"]) if trial["run"] in names else None
            if not result:
                continue
            assert result["receipt"]==trial["receipt_sha256"]
            for item,ref in zip(result["finished"],[v for v in trial["replies"] if v["status"]=="finished"],strict=True):
                assert item["object"]==ref["object_id"]
                for key,field in (("finish_ms","trigger_to_drain_ms"),("onset_ms","onset_ms"),
                                  ("confirmed_after_ms","confirmed_after_ms"),("from_first_presence_ms","first_to_drain_ms")):
                    assert abs(item[key]-ref[field])<.01
    print(json.dumps(runs,indent=2))
