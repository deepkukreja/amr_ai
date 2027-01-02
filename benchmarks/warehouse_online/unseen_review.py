"""Two-stage audit of retained unseen-ID trials. No simulator, GPU or speaker."""
import json
import re
import sys
import tempfile
import wave
import hashlib
import subprocess
from pathlib import Path
from collections import Counter
import cv2
import numpy as np
from verify_cartons import check,sha

NAMES=("quadU14","quadU24","quadU34","quadUhold4")

def load(path):
    return json.loads(path.read_bytes())

def tracker_pass(root,names=NAMES,local_tracker=False):
    sys.path.insert(0,str(Path(__file__).resolve().parent/"det"/"fast"))
    if local_tracker:
        sys.path.insert(0,str(root))
    from track import Tracker,observe
    out={}
    for name in names:
        folder=root/name
        records=load(folder/"receipt.json")["frames"]
        assert len(records)==35
        tracker=Tracker(records[0]["row"]["session"])
        distinct={v:set() for v in ("left","right","rear")}
        for i,e in enumerate(records):
            f,r=e["frame"],e["row"]
            t=1000000000+i*100000000
            assert f["rgb_ns"]==f["lidar_ns"]==f["depth_ns"]==r["source_ns"]==t
            assert r["due"]==f["bound"]==min(f["bounds"].values())
            assert set(f["bounds"])=={"image","depth_image","scan",*distinct}
            for side,unique in distinct.items():
                path=folder/side/(f["stem"]+".rgb")
                h=sha(path)
                assert f["views"][side]==dict(source_ns=t,sha256=h)
                assert path.stat().st_size==320*192*3
                unique.add(h)
            for sub,ext in (("scenes",".png"),("depth",".npy"),("lidar",".npz")):
                path=folder/sub/(f["stem"]+ext)
                assert sha(path)==f["sha256"][path.name]
            obs=observe(folder,f,dict(width=480,height=270,fx=300,fy=300,cx=240,cy=135),t,connected_panel=True)
            if local_tracker:
                reset=name in ("quadLsplit4","quadMsplit4","quadNsplit4") and i in (7,24)
                assert f.get("injected_track_reset",False)==reset
                if reset:
                    tracker.prev=None
            rec=tracker.step(f,*obs)
            for k in ("stem","sequence","session","track_id","label","continuity","state"):
                assert rec[k]==r[k],(name,i,k)
            for k in ("roi","support","u","surfaces"):
                assert rec["evidence"].get(k)==r["evidence"].get(k)
        out[name]=dict(receipt=sha(folder/"receipt.json"),sets=len(records),
                       distinct={v:len(s) for v,s in distinct.items()})
    return out

def phrase(code):
    assert re.fullmatch("[A-Z]{2}[0-9]{2}",code)
    a,b,c,d=code
    return f"{a} {b} {c}"+(" " if c=="0" else "")+d+"."

def recreate(codes,formatter=phrase,rate=6,voice="Microsoft Zira Desktop"):
    script=r'''
$ErrorActionPreference="Stop"
Add-Type -AssemblyName System.Speech
$v=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
 $v.SetOutputToNull()
 $v.SelectVoice("Microsoft Zira Desktop")
 $v.Rate=6
 foreach($entry in (Get-Content -Raw requests.json | ConvertFrom-Json)) {
  $v.SetOutputToWaveFile((Join-Path (Get-Location) ($entry.code+".wav")))
  $v.Speak($entry.text)
  $v.SetOutputToNull()
 }
} finally { $v.Dispose() }
'''
    if not codes:
        return {}
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp)
        assert type(rate) is int and -10<=rate<=10
        assert re.fullmatch(r"Microsoft [A-Za-z ]+ Desktop",voice)
        script=script.replace("Microsoft Zira Desktop",voice)
        script=script.replace("$v.Rate=6",f"$v.Rate={rate}")
        (base/"requests.json").write_text(json.dumps([dict(code=c,text=formatter(c)) for c in sorted(codes)]))
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                       check=True,cwd=temp,timeout=45)
        return {c:sha(base/(c+".wav")) for c in codes}

def window(folder,rows,ids,arrivals,r,expected,decoded,formatter=phrase,record_partial_variation=False):
    pos={x["stem"]:j for j,x in enumerate(rows)}
    i=pos[r["origin"]]
    o=rows[i]
    trig=o["due"]
    code=o["printed"]
    p=r["prediction"]
    image=cv2.imread(str(folder/"scenes"/(o["stem"]+".png")))
    l,h=o["evidence"]["u"]
    u,v=(l+h)//2,o["evidence"]["v"]
    radius=max(90,round(.95*(h-l)))
    patch=image[max(0,v-radius):v+radius,max(0,u-radius):u+radius]
    crop=cv2.imencode(".png",cv2.resize(patch,(224,224),interpolation=cv2.INTER_AREA))[1]
    assert hashlib.sha256(crop).hexdigest()==p["input_sha"]
    entry=dict(origin=o["stem"],expected=ids[i],read=code,model=p["label"],
               qwen_ms=round(p["ms"],2),status=r["status"],blocks=len(r["chunks"]))
    if not r["chunks"]:
        if "replacement_seen" in r:
            j=pos[r["replacement_seen"]]
            entry["held_ok"]=(ids[i]==code and rows[j]["printed"]==ids[j]==r.get("last_id")!=code
                              and rows[j]["track_id"]!=o["track_id"] and None in ids[i:j]
                              and r["status"]=="id_changed_or_unreadable")
        return entry
    path=folder/(o["stem"]+".wav")
    assert p["label"]=="box" and code==r["printed"] and r["text"]==formatter(code)
    assert sha(path)==r["sha"]
    entry["regenerated_exact"]=r["sha"]==expected.get(code)
    if not record_partial_variation or (r["status"]=="finished" and folder.parent.name not in ("angles","zeros","onset_more","onset_base_more","glyph_blind","steady_blind","clear_blind","clear_base")):
        assert entry["regenerated_exact"]
    with wave.open(str(path)) as w:
        assert w.getnchannels()==1 and w.getsampwidth()==2 and w.getframerate()==r["rate"]
        pcm=w.readframes(w.getnframes())
    a,b=r["trim"]
    assert not any(pcm[:2*a]+pcm[2*b:]) and any(pcm[2*a:2*b])
    sent=end=last=0
    for t,key,age,n in r["chunks"]:
        j=pos[key]
        x=rows[j]
        assert t>last and i<j and arrivals[j]<=t and 0<=age==t-x["due"]<=250000000
        assert n==min(2*(b-a)-sent,2*(r["rate"]//50)) and n>0
        assert x["printed"]==code and x["confidence"]>=.95 and x["track_id"]==o["track_id"]
        if ids[j]!=code:
            entry["wrong_id_audio"]=True
        sent+=n
        last=t
        end=max(t,end)+(n//2*10**9+r["rate"]-1)//r["rate"]
    entry.update(onset_ms=round((r["chunks"][0][0]-trig)/1e6,2),audio_sha=r["sha"])
    entry["sent_ms"]=round(sent*500/r["rate"],2)
    if r["status"]!="finished":
        return entry
    assert sent==2*(b-a)
    end=max(end,r["end"])
    status=check(rows,ids,i,end)
    j=next((k for k,y in enumerate(rows) if y["due"]>=end),None)
    final=pos[r["final_stem"]]
    if not (arrivals[final]<=end and 0<=end-rows[final]["due"]<=250000000):
        status="expired"
    transcript=decoded.get(r["sha"],"")
    exact=re.sub("[^A-Z0-9]","",transcript.upper())==code
    entry.update(strict=status,transcript=transcript,exact=exact,
                 finish_ms=round((end-trig)/1e6,2),
                 from_presence_ms=round((end-rows[ids.index(ids[i])]["due"])/1e6,2),
                 post_ms=None if j is None else round((rows[j]["due"]-end)/1e6,2))
    if status=="verified":
        for change in (dict(printed=None),dict(confidence=.94),dict(track_id="other"),dict(age_ms=251)):
            mutated=rows.copy()
            mutated[j]=dict(mutated[j],**change)
            assert check(mutated,ids,i,end)!="verified"
        assert check(rows[:j],ids,i,end)!="verified"
    return entry

def score(root,name,manifest,decoded,wavs,reader,tracked,formatter=phrase,record_partial_variation=False):
    folder=root/name
    receipt=load(folder/"receipt.json")
    truth=load(folder/"truth.json")
    assert tracked["receipt"]==sha(folder/"receipt.json")
    assert receipt["exit"]==receipt["motion_requests"]==0
    pair=manifest[name]["ids"]
    ids=[]
    rows=[]
    counts=Counter()
    rejected=[]
    tracks={}
    for e in receipt["frames"]:
        row=e["row"]
        s=row["stem"]
        t=truth[s+".png"]
        assert all(abs(c["source_ns"]-row["source_ns"])<15000000 for c in [t["rig"]]+t["crossing"])
        inside=[k for k,p in enumerate(t["crossing"]) if abs(p["xyz"][1]-t["rig"]["xyz"][1])<=1]
        assert len(inside)<=1
        current=pair[inside[0]] if inside else None
        assert current==t["target"]["id"]
        ids.append(current)
        rows.append(row)
        if current:
            counts["present"]+=1
        if row["label"]=="box":
            image=cv2.imread(str(folder/"scenes"/(s+".png")))
            roi=row["evidence"]["roi"]
            text,confidence=reader(image,roi)
            read=text if re.fullmatch("[A-Z]{2}[0-9]{2}",text) and confidence>=.95 else None
            if row.get("injected_unreadable"):
                assert "drop" in name and read and not counts["injected"]
                counts["injected"]+=1
                read=None
            assert abs(confidence-row["confidence"])<.0001 and read==row.get("printed")
            counts["ocr_attempts"]+=1
            if not read:
                rejected.append(dict(index=e["frame"]["index"],raw=text,confidence=round(confidence,4)))
            if read:
                counts["correct" if read==current else "wrong"]+=1
                if current:
                    u,v=(roi[0]+roi[2])//2,(roi[1]+roi[3])//2
                    z=np.load(folder/"depth"/(s+".npy"))[v,u]
                    y=(240-u)*float(z)/300+t["rig"]["xyz"][1]
                    center=t["crossing"][inside[0]]["xyz"][1]
                    yaw=manifest[name].get("yaw",0)
                    # The printed panel is 435 mm forward of the carton origin.
                    assert abs(y-(center-.435*np.sin(yaw)))<.13
        if row["track_id"] and current:
            tracks.setdefault(row["track_id"],set()).add(current)
    assert all(len(v)==1 for v in tracks.values())
    arrivals=[x["due"]+round(x["age_ms"]*1e6) for x in rows]
    assert all(x<y for x,y in zip(arrivals,arrivals[1:]))
    replies=[window(folder,rows,ids,arrivals,r,wavs,decoded,formatter,record_partial_variation) for r in receipt["replies"]]
    targets=[]
    for code in pair:
        samples=[r for r,c in zip(rows,ids) if c==code]
        assert samples
        events=[r for r in replies if r["expected"]==code]
        starts=[x for x in events if x["blocks"]]
        held="hold" in name and code==pair[0]
        strict=len(starts)==1 and starts[0].get("strict")=="verified"
        passed=(not starts and any(x.get("held_ok") for x in events)) if held else (strict and starts[0]["exact"])
        targets.append(dict(id=code,visible=len(samples),correct=sum(x.get("printed")==code for x in samples),
                            wrong=sum(bool(x.get("printed")) and x["printed"]!=code for x in samples),
                            starts=len(starts),held=held,strict=strict,passed=passed))
    return dict(name=name,inputs=tracked,truth=sha(folder/"truth.json"),counts=dict(counts),
                peak_age_ms=round(max(x["age_ms"] for x in rows),2),targets=targets,replies=replies,rejected=rejected)

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    root=Path(sys.argv[2]).resolve()
    if sys.argv[1]=="prepare":
        # Rebuild recorded Windows line endings in a fresh directory before hash checks.
        source=Path(__file__).resolve().parent
        root.mkdir()
        for name in ("panel.py","geometry.py","track.py","specialist.py","run.py","quad_voice.ps1",
                     "read_id.py","listen.py","variants.json","producer.py","frozen.json"):
            parent="det/fast" if name in ("panel.py","geometry.py","track.py","specialist.py") else (
                "unseen_fixture" if name in ("variants.json","producer.py","frozen.json") else "id_verify")
            text=(source/parent/name).read_text(encoding="utf8")
            if name=="quad_voice.ps1":
                text=text.rstrip()+chr(10)*2
            if name in ("run.py","producer.py","quad_voice.ps1","variants.json"):
                text=text.replace(chr(10),chr(13)+chr(10))
            (root/name).write_bytes(text.encode("utf8"))
    pins=load(root/"frozen.json")
    for name,h in pins.items():
        assert sha(root/name)==h,name
    assert pins["variants.json"]=="d077e7ff80cd24eef2e20ec031ad724890216cd6bb68e7f14863ceb97b99f927"
    cv2.setNumThreads(1)
    if sys.argv[1]=="prepare":
        print("Prepared frozen runner")
        sys.exit(0)
    if sys.argv[1]=="track":
        result=tracker_pass(root)
    elif sys.argv[1]=="score":
        manifest=load(root/"variants.json")
        assert len(set(c for n in NAMES[:3] for c in manifest[n]["ids"]))==6
        decoded=load(root/"final-decode.json")
        sys.path.insert(0,str(root))
        from read_id import read,rec
        tracked=load(Path(sys.argv[3]))
        codes={e["row"]["printed"] for n in NAMES for e in load(root/n/"receipt.json")["frames"] if e["row"].get("printed")}
        wavs=recreate(codes)
        result=dict(variants=sha(root/"variants.json"),model=sha(rec),runs=[
            score(root,n,manifest,decoded,wavs,read,tracked[n]) for n in NAMES])
    else:
        raise ValueError("track or score")
    print(json.dumps(result,indent=2))
