"""Independent four-view ID acceptance. Windows Python, file-only Zira and CPU OCR."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import wave

import cv2
import numpy as np


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synthesize(folder,paired):
    script = r'''
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$v=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
 $v.SetOutputToNull()
 $v.SelectVoice("Microsoft Zira Desktop")
 $v.Rate=7
 foreach ($id in @("HD47","MX82")) {
  $v.SetOutputToWaveFile((Join-Path (Get-Location) ($id+".wav")))
  $v.Speak(($id.ToCharArray() -join " ")+".")
  $v.SetOutputToNull()
 }
} finally { $v.Dispose() }
'''
    if paired:
        script=script.replace("$v.Rate=7","$v.Rate=6").replace(
            '($id.ToCharArray() -join " ")','($id[0].ToString()+" "+$id[1]+" "+$id.Substring(2))')
    subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                   check=True,cwd=folder,timeout=30)
    return {k:sha(Path(folder)/(k+".wav")) for k in ("HD47","MX82")}


def check(rows, ids, first, end):
    last=next((j for j,x in enumerate(rows) if x["due"]>=end),None)
    if last is None:
        return "no confirmation"
    o=rows[first]
    for j in range(first,last+1):
        x=rows[j]
        if not (x["state"]=="occupied" and x["label"]=="box" and x["track_id"]
                and all(o[k]==x[k] for k in ("session","sequence","track_id"))
                and ids[j]==x.get("printed")==o["printed"] and x.get("confidence",0)>=.95):
            return "identity lost"
        if not 0<=x["age_ms"]<=250 or (j>first and
                x["due"]+round(x["age_ms"]*1e6)-rows[j-1]["due"]>250000000):
            return "expired"
    return "verified"


def run(root, expected, read, paired):
    d=json.loads((root/"receipt.json").read_bytes())
    truth=json.loads((root/"truth.json").read_bytes())
    assert len(d["frames"])==len(truth)==35 and d["exit"]==d["motion_requests"]==0
    rows=[]
    ids=[]
    ocr=0
    for i,e in enumerate(d["frames"]):
        f,x=e["frame"],e["row"]
        s=x["stem"]
        t=(10+i)*100000000
        assert f["stem"]==s and f["rgb_ns"]==f["lidar_ns"]==f["depth_ns"]==x["source_ns"]==t
        assert f["bound"]==min(f["bounds"].values())==x["due"]
        assert set(f["views"])=={"left","right","rear"}
        for v,m in f["views"].items():
            assert m["source_ns"]==t and sha(root/v/(s+".rgb"))==m["sha256"]
        for folder,ext in (("scenes",".png"),("depth",".npy"),("lidar",".npz")):
            assert sha(root/folder/(s+ext))==f["sha256"][s+ext]
        pose=truth[s+".png"]
        assert all(abs(c["source_ns"]-t)<15000000 for c in [pose["rig"]]+pose["crossing"])
        inside=[j for j,c in enumerate(pose["crossing"]) if abs(c["xyz"][1]-pose["rig"]["xyz"][1])<=1]
        assert len(inside)<=1
        code=("HD47","MX82")[inside[0]] if inside else None
        assert code==pose["target"]["id"]
        if x["label"]=="box":
            ocr+=1
            roi=x["evidence"]["roi"]
            image=cv2.imread(str(root/"scenes"/(s+".png")))
            text,score=read(image,roi)
            value=text if score>=.95 and re.fullmatch("[A-Z]{2}[0-9]{2}",text) else None
            assert value==x.get("printed") and abs(score-x["confidence"])<.0001
            if value:
                assert value==code and x["evidence"]["support"]>=3 and x["evidence"]["surfaces"]==1
                # Independent panel centre compared with lateral position of the selected body.
                depth=np.load(root/"depth"/(s+".npy"))
                u,v=(roi[0]+roi[2])//2,(roi[1]+roi[3])//2
                y=(image.shape[1]/2-u)*float(depth[v,u])/(image.shape[1]/1.6)
                assert abs(y+pose["rig"]["xyz"][1]-pose["crossing"][inside[0]]["xyz"][1])<.08
        ids.append(code)
        rows.append(x)
    positions={x["stem"]:i for i,x in enumerate(rows)}
    arrivals=[x["due"]+round(x["age_ms"]*1e6) for x in rows]
    assert len(positions)==35 and all(a<b for a,b in zip(arrivals,arrivals[1:]))
    results=[]
    for r in d["replies"]:
        i=positions[r["origin"]]
        o=rows[i]
        code=o["printed"]
        phrase=" ".join([*code[:2],code[2:]] if paired else code)+"."
        assert r["printed"]==ids[i]==code and r["text"]==phrase
        assert r["prediction"]["label"]=="box"
        image=cv2.imread(str(root/"scenes"/(r["origin"]+".png")))
        left,right=o["evidence"]["u"]
        u,v=(left+right)//2,o["evidence"]["v"]
        rad=max(90,round((right-left)*.95))
        patch=image[max(0,v-rad):v+rad,max(0,u-rad):u+rad]
        raw=cv2.imencode(".png",cv2.resize(patch,(224,224),interpolation=cv2.INTER_AREA))[1]
        assert hashlib.sha256(raw).hexdigest()==r["prediction"]["input_sha"]
        path=root/(r["origin"]+".wav")
        assert sha(path)==r["sha"]==expected[code]
        if not r["chunks"]:
            assert "hold" in root.name and code=="HD47" and r["last_id"]=="MX82"
            j=positions[r["replacement_seen"]]
            assert r["status"]=="id_changed_or_unreadable" and rows[j]["track_id"]!=o["track_id"]
            assert rows[j]["printed"]==ids[j]=="MX82" and None in ids[i:j]
            results.append(dict(id=code,status="held silent",blocks=0))
            continue
        with wave.open(str(path)) as w:
            assert w.getframerate()==r["rate"] and w.getnchannels()==1 and w.getsampwidth()==2
            pcm=w.readframes(w.getnframes())
        a,b=r["trim"]
        assert not any(pcm[:2*a]+pcm[2*b:]) and any(pcm[2*a:2*b])
        sent=finish=last=0
        for t,key,age,n in r["chunks"]:
            j=positions[key]
            x=rows[j]
            assert t>last and i<j and arrivals[j]<=t and 0<=age==t-x["due"]<=250000000
            assert x["track_id"]==o["track_id"] and ids[j]==x["printed"]==code and x["confidence"]>=.95
            assert n==min(2*(b-a)-sent,2*(r["rate"]//50)) and n>0
            sent+=n
            last=t
            finish=max(finish,t)+(n//2*10**9+r["rate"]-1)//r["rate"]
        assert r["status"]=="finished" and sent==2*(b-a)
        end=max(r["end"],finish)
        last_observed=max(k for k,t in enumerate(arrivals) if t<=r["end"])
        assert rows[last_observed]["stem"]==r["final_stem"]
        assert end-rows[last_observed]["due"]<=250000000
        status=check(rows,ids,i,end)
        j=next(k for k,x in enumerate(rows) if x["due"]>=end)
        if status=="verified":
            for change in (dict(printed=None),dict(track_id="replacement"),dict(confidence=.94),dict(age_ms=251)):
                copy=rows.copy()
                copy[j]=dict(rows[j],**change)
                assert check(copy,ids,i,end)!="verified"
            assert check(rows[:j],ids,i,end)!="verified"
        results.append(dict(id=code,status=status,blocks=len(r["chunks"]),
            onset_ms=round((r["chunks"][0][0]-o["due"])/1e6,2),finish_ms=round((end-o["due"])/1e6,2),
            post_ms=round((rows[j]["due"]-end)/1e6,2),post_id=rows[j].get("printed"),
            post_stem=rows[j]["stem"],post_score=rows[j].get("confidence")))
    assert [item["id"] for item in results]==["HD47","MX82"]
    return dict(name=root.name,receipt=sha(root/"receipt.json"),truth=sha(root/"truth.json"),
                reads=ocr,answers=results)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    base=Path(sys.argv[1]).resolve()
    sys.path.insert(0,str(base))
    from read_id import read,rec
    paired=all(name.startswith("quadFace") for name in sys.argv[2:])
    with tempfile.TemporaryDirectory() as folder:
        expected=synthesize(folder,paired)
    report=dict(model=sha(rec),reader=sha(base/"read_id.py"),audio=expected,
                runs=[run(base/name,expected,read,paired) for name in sys.argv[2:]])
    if paired:
        assert len(report["runs"])>=3
        assert sum("hold" in trial["name"] for trial in report["runs"])>=1
        assert sum("hold" not in trial["name"] for trial in report["runs"])>=2
        decoded=json.loads((base/"final-decode.json").read_bytes())
        for code,h in expected.items():
            assert re.sub("[^A-Z0-9]","",decoded[h].upper())==code
        report["decoded"]=decoded
        for trial in report["runs"]:
            assert [r["status"] for r in trial["answers"]]==[
                "held silent" if "hold" in trial["name"] else "verified","verified"]
    print(json.dumps(report,indent=2))
