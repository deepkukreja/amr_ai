"""Replay original timings through Voice, independently of the cutoff simulator."""
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"warehouse_refresh"/"voice"))
from voice import Voice

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def exercise(data,r,wav,text):
    origin=r["origin"]
    events=iter(e for e in data["frames"] if e["row"]["source_ns"]>=origin["source_ns"])
    first=next(events)
    assert first["row"]==origin
    def arrival(e):
        return e["due"]+round(e["row"]["age_ms"]*1e6)
    now=arrival(first)
    pending=next(events,None)
    def advance(end):
        nonlocal now,pending
        while pending and arrival(pending)<=end:
            now=arrival(pending)
            voice.observe(pending["row"])
            pending=next(events,None)
        now=end
    def render(path,line):
        assert line==text
        shutil.copyfile(wav,path)
        advance(r["dispatch_ns"])
    with tempfile.TemporaryDirectory() as temp:
        voice=Voice(temp,renderer=render,clock=lambda:now,pace=True,
                    sleep=lambda seconds:advance(now+round(seconds*1e9)))
        assert voice.observe(origin)
        receipt=voice.dispatch(origin,text)
        assert receipt["submitted"] and receipt["latest"]==r["latest"]
        assert receipt["motion_requests"]==0
        assert voice.dispatch(origin,text)["reason"]=="duplicate"
        return "finished" if receipt["completed"] else receipt["reason"]

def verify(root,short):
    report=json.loads((short/"comparison.json").read_bytes())
    for path,h in report["inputs"].items():
        assert sha(root/path.replace(chr(92),"/"))==h
    out=[]
    for pair in report["pairs"]:
        name=pair["run"]
        seq=pair["baseline"]["sequence"]
        data=json.loads((root/name/(seq+".json")).read_bytes())
        r=next(a["receipt"] for a in data["replies"] if a["stem"]==pair["stem"])
        long_file=root/name/seq/r["wav"]
        short_file=short/name/seq/(pair["stem"]+".wav")
        assert sha(long_file)==r["wav_sha256"] and sha(short_file)==pair["sha256"]
        long_stop=exercise(data,r,long_file,r["text"])
        short_stop=exercise(data,r,short_file,pair["text"])
        out.append(dict(run=name,stem=pair["stem"],text=pair["text"],original=long_stop,
                        short=short_stop,previous=pair["short"]["stop"],wav_sha256=pair["sha256"]))
        for stop,mode in ((long_stop,"baseline"),(short_stop,"short")):
            if stop!=pair[mode]["stop"]:
                print(name,pair["stem"],mode,pair[mode]["stop"],"->",stop)
            assert (stop=="finished")==(pair[mode]["stop"]=="finished"),out[-1]
    assert len({(p["run"],p["stem"]) for p in out})==len(out)==12
    return out

if __name__=="__main__":
    result=verify(Path(sys.argv[1]),Path(sys.argv[2]))
    print("Completed long, short",*[sum(x[k]=="finished" for x in result) for k in ("original","short")])
    Path(sys.argv[3]).write_text(json.dumps(result,indent=2)+"\n")
