"""Verify fresh carton trials. No new live inference or motion."""
from pathlib import Path
import hashlib
import json
import re
import sys

from unseen_review import tracker_pass, score, recreate, sha, load

NAMES=("quadF14","quadF24","quadF34","quadFhold4","quadFdrop4")
PIN="ad938e7042ab5de5b5bd32adfad732422cfad6e6002506343bc2355d0bb8adc3"
CHALLENGE="320ea501cf4aca2a8371c1aa828816de8e8338a08e34913ad0e260ea0a6f8d27"

def validate_sources(root):
    files=load(root/"pins.json")
    for k,digest in files.items():
        path=root/k
        if not path.exists() and k in ("panel.py","geometry.py","specialist.py","track.py"):
            path=Path(__file__).resolve().parent/"det"/"fast"/k
        data=path.read_bytes().replace(b"\r\n",b"\n")
        # The frozen SAPI worker had an extra blank line after the closing brace.
        if k=="quad_voice.ps1" and data.endswith(b"}\n") and hashlib.sha256(data).hexdigest()!=digest:
            data+=b"\n"
        assert hashlib.sha256(data).hexdigest()==digest,k
    assert files["variants.json"]==PIN

def review(root,track_log,transcripts=None,selected=None,count=3,voice="Microsoft Zira Desktop",references=None):
    sys.path.insert(0,str(root))
    from read_id import read,rec
    from speech import phrase
    config=load(root/"variants.json")
    ordinary=[k for n in NAMES[:count] for k in config[n]["ids"]]
    prior={"HD47","MX82","VV52","HZ80","IV29","AP04","IY47","YZ73","CP25","BK39","PN47","KD63"}
    if root.name in ("onset_more","onset_base_more"):
        assert count==6 and len(set(ordinary))==4
        assert ordinary==[ordinary[i] for i in (0,1,2,3,1,0,3,2,0,1,2,3)]
        assert all(config[n]["ids"]==["AX14","FQ44"] for n in NAMES[6:])
    elif root.name in ("onset","onset_base","glyph_blind","steady_blind","steady_repeat","clear_blind","clear_base"):
        assert count==6 and len(set(ordinary))==2
        assert ordinary==[ordinary[i] for i in (0,1,0,1,1,0,1,0,0,1,1,0)]
        assert config[NAMES[-1]]==config[NAMES[-2]]==config[NAMES[4]]
    elif root.name=="zeros":
        assert len(set(ordinary))==2 and count==2
    elif root.name=="angles":
        assert len(set(ordinary))==4 and count==10
    elif root.name=="digits":
        assert len(set(ordinary))==4 and count==12
        for i in range(0,12,4):
            assert ordinary[2*i:2*i+4]==ordinary[:4]
            assert ordinary[2*i+4:2*i+8]==[ordinary[j] for j in (1,0,3,2)]
    elif PIN==CHALLENGE:
        prior.update("MD61 YQ23 IA21 FA01 QT75 WM69".split())
        assert len(set(ordinary))==4 and all(s[1]=="A" for s in ordinary)
    else:
        assert len(set(ordinary))==2*count
        if len(NAMES)==count+2:
            assert config[NAMES[-1]]==config[NAMES[-2]]==config[NAMES[0]]
    assert not set(ordinary)&prior and (count==4 or any(s[2]=="0" for s in ordinary))
    decoded=load(root/"final-decode.json") if transcripts is None else transcripts
    receipts={n:load(root/n/"receipt.json") for n in (selected or NAMES)}
    codes={f["row"]["printed"] for d in receipts.values() for f in d["frames"] if f["row"].get("printed")}
    rate=int(re.search(r"\.Rate\s*=\s*(\d+)",(root/"quad_voice.ps1").read_text()).group(1))
    if PIN==CHALLENGE:
        assert all(code[1]=="A" for code in codes)
        rate=3
    expected=recreate(codes,phrase,rate,voice) if references is None else references
    reports=[]
    for name,d in receipts.items():
        result=score(root,name,config,decoded,expected,read,track_log[name],phrase,
                     record_partial_variation=references is not None)
        rows=[e["row"] for e in d["frames"]]
        pos={r["stem"]:i for i,r in enumerate(rows)}
        events={}
        for event in result["replies"]:
            i=pos[event["origin"]]
            row=rows[i]
            assert row["track_id"] and re.fullmatch("[A-Z]{2}[0-9]{2}",row["printed"])
            events.setdefault(row["track_id"],[]).append((i,event))
        retries=[]
        for group in events.values():
            assert len(group)<=2
            if len(group)==1:
                continue
            (a,old),(b,new)=group
            assert a<b and not old["blocks"] and old["status"] in ("lost","expired","unconfirmed","id_changed_or_unreadable")
            missing=[j for j in range(a+1,b) if not rows[j].get("printed")]
            assert rows[b]["source_ns"]>rows[a]["source_ns"]
            if new["blocks"]:
                first=next(r for r in d["replies"] if r["origin"]==new["origin"])["chunks"][0]
                assert pos[first[1]]>b
            retries.append(dict(first=a,next=b,unreadable=missing,started=bool(new["blocks"]),
                                strict=new.get("strict")=="verified",exact=new.get("exact",False)))
        result["retries"]=retries
        if "drop" in name:
            lost=[i for i,x in enumerate(rows) if x.get("injected_unreadable")]
            result["drop_recovered"]=len(lost)==1 and any(lost[0] in r["unreadable"] and r["strict"] for r in retries)
        result["deadline_gaps"]=sum((cur["due"]-pre["due"])/1e6+cur["age_ms"]>250 for pre,cur in zip(rows,rows[1:]))
        reports.append(result)
    regular=reports[:count]
    targets=[t for r in regular for t in r["targets"]]
    summary=dict(present=sum(t["visible"] for t in targets),reads=sum(t["correct"] for t in targets),
                 wrong=sum(r["counts"].get("wrong",0) for r in regular),
                 started=sum(t["starts"] for t in targets),strict=sum(t["strict"] for t in targets),
                 transcript_and_timing=sum(t["passed"] for t in targets))
    if len(reports)==count+2 and "drop" in NAMES[count+1]:
        summary.update(held_silent=reports[count]["targets"][0]["passed"],recovered=reports[count+1]["drop_recovered"])
    return dict(summary=summary,ocr_model=sha(rec),fixture=PIN,rate=rate,runs=reports)

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    root=Path(sys.argv[2]).resolve()
    if root.name=="challenge":
        PIN=CHALLENGE
        NAMES=("quadA14","quadA24")
    validate_sources(root)
    if sys.argv[1]=="track":
        report=tracker_pass(root,NAMES)
    elif sys.argv[1]=="score":
        report=review(root,load(Path(sys.argv[3])))
    else:
        raise ValueError("track or score")
    print(json.dumps(report,indent=2))
