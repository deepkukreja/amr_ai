"""Repeat two previously observed labels in both orders without an audio device."""
import json
import subprocess
import sys
import time
import wave
from pathlib import Path
import numpy as np
from unseen_review import sha,load

def render(root,output):
    from speech import phrase
    script=(root/"quad_voice.ps1").read_text()
    rows=[]
    output.mkdir()
    for order in (("TP00","WQ00","TP00"),("WQ00","TP00","WQ00")):
        with subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
            assert proc.stdout.readline().strip()=="ready"
            for code in order:
                key=str(len(rows))
                path=output/(key+".wav")
                t=time.perf_counter()
                print(json.dumps(dict(path=str(path),text=phrase(code))),file=proc.stdin,flush=True)
                assert proc.stdout.readline().strip()=="done"
                elapsed=(time.perf_counter()-t)*1000
                with wave.open(str(path)) as w:
                    assert w.getframerate()==22050 and w.getnchannels()==1 and w.getsampwidth()==2
                    pcm=np.frombuffer(w.readframes(w.getnframes()),"<i2")
                active=np.flatnonzero(pcm)
                a,b=max(0,int(active[0])-441),min(len(pcm),int(active[-1])+442)
                rows.append(dict(origin=key,status="finished",sha=sha(path),trim=[a,b],
                                 render_ms=round(elapsed,2),duration_ms=round((b-a)/22.05,2)))
            proc.stdin.close()
            assert proc.wait(timeout=10)==0
    (output/"receipt.json").write_text(json.dumps(dict(replies=rows)))

def score(output,transcripts):
    from phonetic_score import decode
    rows=load(output/"receipt.json")["replies"]
    hashes={}
    for row,code in zip(rows,("TP00","WQ00","TP00","WQ00","TP00","WQ00"),strict=True):
        digest=sha(output/(row["origin"]+".wav"))
        assert digest==row["sha"]==hashes.setdefault(code,digest)
        row.update(code=code,transcript=transcripts[digest],exact=decode(transcripts[digest])==code)
    return rows

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    root=Path(sys.argv[1]).resolve()
    sys.path.insert(0,str(root))
    output=root/"voice_check"
    if len(sys.argv)==2:
        render(root,output)
    else:
        print(json.dumps(score(output,load(Path(sys.argv[2]))),indent=2))
