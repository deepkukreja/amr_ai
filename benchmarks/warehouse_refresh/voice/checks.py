from voice import Voice
import json,tempfile,wave
from pathlib import Path
def obs(i,**change):
    return dict(session="sim",sequence="s0",track_id="one",stem=str(i),state="occupied",label="crate",x_m=1.2,source_ns=1000000000+i*100000000)|change
line="I see a crate ahead."
def run(mode):
    now=[0]
    def render(path,text):
        with wave.open(str(path),"wb") as f:
            f.setparams((1,2,22050,0,"NONE",""))
            f.writeframes(bytes(200))
        if mode=="no advance":return
        now[0]+=100000000
        change={"session":{"session":"other"},"replacement":{"track_id":"two"},"class":{"label":"box"},"ambiguous":{"continuity":"ambiguous"},"clear":{"state":"no_support"},"reset":{"continuity":"new"},"missing":{"x_m":None},"frozen":{"source_ns":1000000000},"gap":{"source_ns":1500000000}}.get(mode,{})
        v.observe(obs(1,**change))
        if mode=="expired":now[0]+=250000001
        elif mode=="boundary":now[0]+=250000000
        elif mode!="gap":
            now[0]+=100000000
            v.observe(obs(2))
    with tempfile.TemporaryDirectory(dir=".") as root:
        v=Voice(root,renderer=render,clock=lambda:now[0])
        v.observe(obs(0))
        r=v.dispatch(obs(0),line)
        assert r["submitted"]==(mode in ("active","boundary")),r
        assert r["motion_requests"]==0
        if r["submitted"]:assert v.dispatch(obs(0),line)["reason"]=="duplicate"
        print(mode,r["reason"])
for name in ("active","boundary","expired","clear","replacement","class","ambiguous","reset","session","missing","frozen","gap","no advance"):run(name)
for name in ("active","clear"):
    frames=[dict(at_ms=100*i,frame=obs(i)) for i in range(51)]
    if name=="clear":frames[2]["frame"]=obs(2,state="no_support",track_id=None)
    Path(name+".json").write_text(json.dumps(dict(origin=obs(0),frames=frames,text=line,dispatch_ms=50)))
