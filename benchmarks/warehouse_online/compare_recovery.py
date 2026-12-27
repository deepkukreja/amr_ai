"""After predictions freeze, compare both versions on exactly the same pixels and ID list."""
from collections import Counter
from pathlib import Path
import importlib.util
import json
import re
import sys
import wave
import numpy as np
import cv2
from unseen_review import load,recreate,phrase,sha

def module(path):
    spec=importlib.util.spec_from_file_location("reader_"+path.parent.name,path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def compare(root,old):
    readers=[module(p/"read_id.py") for p in (old,root)]
    from speech import phrase as updated
    diff=Counter()
    codes=[]
    limit={"digits":2,"repeats":4}.get(root.name,3)
    names=["quadL004","quadL014"] if root.name=="angles" else list(load(root/"variants.json"))[:limit]
    if root.name=="zeros": names=["quadZ14"]
    for name in names:
        folder=root/name
        truth=load(folder/"truth.json")
        codes.extend(load(root/"variants.json")[name]["ids"])
        for e in load(folder/"receipt.json")["frames"]:
            r=e["row"]
            if r["label"]!="box":
                continue
            frame=r["stem"]+".png"
            im=cv2.imread(str(folder/"scenes"/frame))
            expected=truth[frame]["target"]["id"]
            outcomes=[]
            for m in readers:
                code,score=m.read(im,r["evidence"]["roi"])
                value=code if re.fullmatch("[A-Z]{2}[0-9]{2}",code) and score>=.95 else None
                outcomes.append("abstain" if value is None else "correct" if value==expected else "wrong")
            diff[" to ".join(outcomes)]+=1
            if root.name in ("repeats","adaptive"):
                diff[str(expected)+" "+ " to ".join(outcomes)]+=1
    rate=int(re.search(r"\.Rate\s*=\s*(\d+)",(root/"quad_voice.ps1").read_text()).group(1))
    baseline=module(old/"speech.py").phrase if root.name in ("clarity","repeats","adaptive","digits","angles","zeros") else phrase
    return diff,codes,[(baseline,6),(updated,rate)]

def generate(root,old,out):
    from subprocess import Popen,PIPE
    diff,codes,versions=compare(root,old)
    assert len(set(codes))==len(codes) and len(codes) in (2,4,6,8)
    out.mkdir()
    replies=[]
    for mode,(formatter,rate) in enumerate(versions):
        worker=root.parent/"recovery" if root.name in ("challenge","clarity") and mode==0 else root
        if root.name in ("repeats","adaptive","digits","angles","zeros") and mode==0:
            worker=old
        script=(worker/"quad_voice.ps1").read_text()
        script=re.sub(r"\.Rate\s*=\s*\d+",".Rate = "+str(rate),script)
        with Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                   stdin=PIPE,stdout=PIPE,text=True) as child:
            assert child.stdout.readline().strip()=="ready"
            for code in codes:
                text=formatter(code)
                path=out/(str(len(replies))+".wav")
                print(json.dumps(dict(path=str(path),text=text)),file=child.stdin,flush=True)
                assert child.stdout.readline().strip()=="done"
                with wave.open(str(path)) as wav:
                    rate_hz=wav.getframerate()
                    samples=np.frombuffer(wav.readframes(wav.getnframes()),"<i2")
                nz=np.flatnonzero(samples)
                lo=max(0,int(nz[0])-rate_hz//50)
                hi=min(len(samples),int(nz[-1])+rate_hz//50+1)
                replies.append(dict(mode=mode,id=code,text=text,origin=path.stem,status="finished",
                                    trim=[lo,hi],sha=sha(path),ms=round((hi-lo)*1000/rate_hz,1)))
            child.stdin.close()
    (out/"receipt.json").write_text(json.dumps(dict(ocr=diff,replies=replies)))

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    root=Path(sys.argv[1]).resolve()
    sys.path.insert(0,str(root))
    if sys.argv[2]=="generate":
        generate(root,Path(sys.argv[3]).resolve(),root/"comparison")
    else:
        report=load(root/"comparison"/"receipt.json")
        tr=load(root/"comparison-transcript.json")
        for r in report["replies"]:
            r["transcript"]=tr[r["sha"]]
            if root.name=="clarity" and r["mode"]:
                from phonetic_score import decode
                r["matched"]=decode(r["transcript"])==r["id"]
            else:
                r["matched"]=re.sub("[^A-Z0-9]","",r["transcript"].upper())==r["id"]
        print(json.dumps(report,indent=2))
