"""Independent review of four moving pairs and two separate fault controls."""
from pathlib import Path
import json
import sys
import re
from collections import Counter
from statistics import median
from unseen_review import load, tracker_pass, sha
from clarity_review import times
import recovery_review as audit

PIN="9d372e3f6b77d7c30d3b766976ac71894ce89ca9603995096d39caf5cd65c086"
NAMES=("quadR14","quadR24","quadR34","quadR44","quadRhold4","quadRdrop4")
OLD=set("HD47 MX82 VV52 HZ80 IV29 AP04 IY47 YZ73 CP25 BK39 PN47 KD63 MD61 YQ23 IA21 FA01 QT75 WM69 HA94 DA07 SA09 KA85 WA76 IQ89 BA67 AA00 SM76 AT99".split())

def group(code):
    return {(True,True):"both",(True,False):"letters",(False,True):"digits",(False,False):"ordinary"}[code[0]==code[1],code[2]==code[3]]

def review(root,tracks):
    sys.path.insert(0,str(root))
    from phonetic_score import decode
    raw=load(root/"final-decode.json")
    decoded={k:decode(v) or "" for k,v in raw.items()}
    worker=(root/"quad_voice.ps1").read_text()
    voice=re.search(r"""SelectVoice\(['"](Microsoft [a-zA-Z ]+ Desktop)['"]\)""",worker)[1]
    from speech import phrase
    refs={}
    for clip in load(root/"comparison"/"receipt.json")["replies"]:
        if clip["mode"]:
            assert phrase(clip["id"])==clip["text"]
            refs[clip["id"]]=sha(root/"comparison"/(clip["origin"]+".wav"))
    count=2 if root.name=="adaptive" else 4
    assert len(refs)==2*count
    result=audit.review(root,tracks,decoded,count=count,voice=voice,references=refs)
    result["voice"]=voice
    times(result,root,count)
    targets=[t for r in result["runs"][:count] for t in r["targets"]]
    ids=[t["id"] for t in targets]
    assert len(set(ids))==count*2 and not OLD.intersection(ids)
    if count==4:
        assert Counter(map(group,ids))==dict(ordinary=2,letters=2,digits=2,both=2)
    else:
        assert not set(ids).intersection("TI17 NN11 UU16 GI00 HI55 HH57 II00 SN58".split())
        assert Counter(map(group,ids))==dict(digits=2,both=2)
    pairs=load(root/"comparison"/"receipt.json")
    assert len(pairs["replies"])==4*count
    assert [r["id"] for r in pairs["replies"]]==ids*2
    # Use the previous alphabet independently for the baseline.
    sys.path.insert(0,str(root.parent/"fast_clarity"))
    del sys.modules["speech"],sys.modules["phonetic_score"]
    from phonetic_score import decode as previous
    records={}
    for r in pairs["replies"]:
        h=r["sha"]
        assert sha(root/"comparison"/(r["origin"]+".wav"))==h
        r["transcript"]=raw[h]
        r["decoded"]=(decode if r["mode"] else previous)(raw[h])
        r["match"]=r["decoded"]==r["id"]
        if r["mode"]:
            records[r["id"]]=r
    for run in result["runs"]:
        replies=load(root/run["name"]/"receipt.json")["replies"]
        for event,r in zip(run["replies"],replies,strict=True):
            if event["blocks"]:
                assert not event.get("wrong_id_audio")
                if event["read"] in records:
                    ref=records[event["read"]]
                    event["paired_exact"]=ref["sha"]==r["sha"] and ref["trim"]==r["trim"]
                    if r["status"]=="finished":
                        assert event["paired_exact"]
            if "transcript" in event:
                event["decoded"]=event["transcript"]
                event["transcript"]=raw[event["audio_sha"]]
    result["paired_audio"]=[dict(mode=mode,matched=sum(r["match"] for r in pairs["replies"] if r["mode"]==mode),
        median_ms=median(r["ms"] for r in pairs["replies"] if r["mode"]==mode)) for mode in (0,1)]
    result["by_group"]={}
    for key in sorted(set(map(group,ids))):
        subset=[t for t in targets if group(t["id"])==key]
        result["by_group"][key]={k:sum(t[k] for t in subset) for k in ("visible","correct","wrong","starts","strict","passed")}
    result["pairs"]=pairs
    return result

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    root=Path(sys.argv[2]).resolve()
    if root.name=="adaptive":
        PIN="b8ea2088f0d243a6704da7a96b2aec78bf9289e8769f58a2357f1003d203a53a"
        NAMES=("quadS14","quadS24")
    audit.PIN=PIN
    audit.NAMES=NAMES
    audit.validate_sources(root)
    if sys.argv[1]=="track":
        report=tracker_pass(root,NAMES)
    elif sys.argv[1]=="score":
        report=review(root,load(Path(sys.argv[3])))
    else: raise ValueError("track or score")
    print(json.dumps(report,indent=2))
