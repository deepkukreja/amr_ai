"""Independent paired live audit. Ground truth is loaded only after acquisition."""
import sys
from pathlib import Path
import json
import statistics
from collections import defaultdict
import recovery_review as prior
from unseen_review import load, tracker_pass

PIN="8dd2470d53b4e14fa9bde69abec70cc361ef7c02fda279c78e3b332eca273fff"
ORDINARY=("quadP14","quadP24","quadP34")
CONTROLS=("quadPhold4","quadPdrop4")

def stats(seq):
    x=sorted(seq)
    return dict(n=len(x),median=round(statistics.median(x),2),p95=round(x[(95*len(x)-1)//100],2))

def times(result,root,count=3):
    timing=defaultdict(list)
    for run in result["runs"][:count]:
        frames=load(root/run["name"]/"receipt.json")["frames"]
        for e in frames:
            f,r=e["frame"],e["row"]
            timing["age"].append(r["age_ms"])
            timing["sensor_bound_span"].append((max(f["bounds"].values())-f["bound"])/1e6)
            timing["acquired_to_observed"].append((f["observed"]-f["acquired"])/1e6)
            if "ocr_ms" in r:
                timing["host_image_and_ocr"].append(r["ocr_ms"])
            if not root.name.endswith("literal"):
                if root.name in ("overlap","fast_clarity","repeats","adaptive","digits","angles"):
                    timing["png_wait"].append(max(0,f["png_ready_ns"]-f["began"])/1e6)
                    timing["png_lead"].append((f["acquired"]-f["png_ready_ns"])/1e6)
                    timing["png_ready_fraction"].append(int(f["png_ready_ns"]<=f["acquired"]))
                got=f["host_received_ns"]
                assert f["bound"]<=got<=f["bound"]+round(r["age_ms"]*1e6)
                timing["bound_to_host"].append((got-f["bound"])/1e6)
                if "ocr_ms" in r:
                    assert got<=f["ocr_start_ns"]<=f["ocr_end_ns"]<=f["bound"]+round(r["age_ms"]*1e6)
                    timing["ocr_only"].append((f["ocr_end_ns"]-f["ocr_start_ns"])/1e6)
                for k,v in f["timing_ms"].items():
                    assert v>=0
                    timing[k].append(v)
        for reply in run["replies"]:
            timing["qwen"].append(reply["qwen_ms"])
            for k in ("onset_ms","from_presence_ms"):
                if k in reply:
                    timing[k].append(reply[k])
    if "png_ready_fraction" in timing:
        result["png_ready_by_acquisition"]=sum(timing.pop("png_ready_fraction"))
    result["ordinary_ms"]={k:stats(v) for k,v in timing.items() if v}
    result["ordinary_expiry_intervals"]=sum(r["deadline_gaps"] for r in result["runs"][:count])

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    root=Path(sys.argv[2]).resolve()
    assert root.name in ("literal","clarity","quiet_literal","quiet_clarity","overlap","fast_clarity")
    new=not root.name.endswith("literal")
    prior.PIN=PIN
    prior.NAMES=ORDINARY+CONTROLS
    prior.validate_sources(root)
    names=prior.NAMES if root.name=="clarity" else ORDINARY
    if sys.argv[1]=="track":
        result=tracker_pass(root,names)
    else:
        assert sys.argv[1]=="score"
        sys.path.insert(0,str(root))
        config=load(root/"variants.json")
        assert not {x for n in ORDINARY for x in config[n]["ids"]}&set("MD61 YQ23 IA21 FA01 QT75 WM69 HA94 DA07 SA09 KA85".split())
        if new:
            from phonetic_score import decode
            raw=load(root/"final-decode.json")
            transcripts={k:decode(v) or "" for k,v in raw.items()}
        else:
            transcripts=load(root/"final-decode.json")
        result=prior.review(root,load(Path(sys.argv[3])),transcripts,names)
        for run in result["runs"]:
            for event in run["replies"]:
                if new and "transcript" in event:
                    event["decoded"]=event["transcript"]
                    event["transcript"]=raw[event["audio_sha"]]
        times(result,root)
    print(json.dumps(result,indent=2))
