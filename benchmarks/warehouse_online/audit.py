"""Independent source, lifetime, deadline and WAV checks. Scoring only."""
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
import wave


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def check(root, run):
    path=root/"manifest.json"
    manifest=load(path)
    truth=load(root/"truth.json")["images"]
    frames={f["stem"]:f for f in manifest["frames"]}
    assert len(frames)==len(truth)==155
    tracks={}
    rows={}
    answers=[]
    for part in sorted(run.glob("s*.json")):
        data=load(part)
        seen=set()
        times=[]
        for event in data["frames"]:
            row=event["row"]
            s=row["stem"]
            assert s not in rows
            rows[s]=event
            ref=frames[s]
            times.append(ref["rgb_ns"])
            assert data["sequence"]==ref["sequence"]==row["sequence"]
            assert row["source_ns"]==ref["depth_ns"]==ref["rgb_ns"]==ref["lidar_ns"]
            assert row["session"]==sha(path)
            for folder,ext in (("scenes",".png"),("depth",".npy"),("lidar",".npz")):
                assert sha(root/folder/(s+ext))==ref["sha256"][s+ext]
            obj=truth[s+".png"]
            if row["track_id"]:
                assert obj["present"] and row["state"]=="occupied"
                tracks.setdefault(row["track_id"],set()).add(obj["target"]["identity"])
        assert times==list(range(1000000000,4000000001,100000000))
        for r in data["replies"]:
            event=rows[r["stem"]]
            origin=event["row"]
            info=dict(sequence=data["sequence"],stem=r["stem"],reason=r["reason"],
                      guess=r["prediction"]["label"],candidate=origin["label"],
                      elapsed_ms=round(r["answer_ms"],1),cached=r["prediction"]["cached"])
            answers.append(info)
            if "released_ns" in r:
                current=max((e for e in data["frames"] if e["due"]<=r["released_ns"]),key=lambda e:e["due"])["row"]
                assert r["reason"]!="accepted" and current["track_id"]!=origin["track_id"]
                info.update(held_from=truth[r["stem"]+".png"]["target"]["id"],
                            held_until=truth[current["stem"]+".png"]["target"]["id"])
                assert (info["held_from"],info["held_until"])==("HD47","MX82")
            if "receipt" not in r:
                assert info["guess"]!=info["candidate"] and r["reason"]=="disagreement"
                continue
            receipt=r["receipt"]
            assert receipt["origin"]==origin and receipt["motion_requests"]==0
            if not receipt["submitted"]:
                assert receipt["sink"]=="suppressed"
                continue
            latest=receipt["latest"]
            key=origin["track_id"]
            assert latest==rows[latest["stem"]]["row"]
            assert key==latest["track_id"] and key not in seen and key
            seen.add(key)
            assert r["duplicate"]=="duplicate" and receipt["sink"]=="os.devnull"
            assert receipt["start_ns"]<receipt["receipt_ns"]<=receipt["dispatch_ns"]
            age=(receipt["dispatch_ns"]-rows[latest["stem"]]["due"])/1e6
            assert 0<=age<=250
            assert origin["source_ns"]<latest["source_ns"]
            assert info["candidate"]==info["guess"]==latest["label"]
            for e in data["frames"]:
                row=e["row"]
                if origin["source_ns"]<=row["source_ns"]<=latest["source_ns"]:
                    assert row["track_id"]==key and row["label"]==info["guess"]
                    assert truth[row["stem"]+".png"]["target"]["identity"]==truth[r["stem"]+".png"]["target"]["identity"]
            real=truth[latest["stem"]+".png"]["target"]["object_class"]
            assert info["guess"]==real or info["guess"]=="unknown obstruction"
            wav=run/data["sequence"]/receipt["wav"]
            assert sha(wav)==receipt["wav_sha256"]
            with wave.open(str(wav)) as src:
                pcm=src.readframes(src.getnframes())
                duration=src.getnframes()/src.getframerate()
            assert any(pcm) and len(pcm)==receipt["bytes"] and hashlib.sha256(pcm).hexdigest()==receipt["pcm_sha256"]
            info.update(latest=latest["stem"],age_ms=round(age,2),output_ms=round(r["total_ms"],1))
            dispatch=receipt["dispatch_ns"]
            end=dispatch+duration*1e9
            identity=truth[r["stem"]+".png"]["target"]["identity"]
            at=max((e for e in data["frames"] if e["due"]<=dispatch),key=lambda e:e["due"])
            assert truth[at["row"]["stem"]+".png"]["target"]["identity"]==identity
            changed=any(truth[e["row"]["stem"]+".png"]["target"]["identity"]!=identity
                        for e in data["frames"] if dispatch<e["due"]<=end)
            info.update(wav_ms=round(duration*1000,1),duration_check="changed" if changed else
                        "unobserved_end" if end>data["frames"][-1]["due"] else "covered")
    assert len(rows)==155 and all(len(ids)==1 for ids in tracks.values())
    samples=[(v["row"],truth[k+".png"]) for k,v in rows.items()]
    ages=[r["age_ms"] for r,t in samples]
    summary=dict(manifest=sha(path),tracks=len(tracks),seen=sum(t["present"] for r,t in samples),
                 hits=sum(r["state"]=="occupied" and t["present"] for r,t in samples),
                 false_presence=sum(r["state"]=="occupied" and not t["present"] for r,t in samples),
                 wrong_names=sum(r["label"] in ("box","crate") and r["label"]!=t["target"]["object_class"] for r,t in samples),
                 median_age_ms=round(median(ages),1),max_age_ms=round(max(ages),1),
                 expired=sum(a>250 for a in ages))
    for kind in ("box","crate","unknown obstruction"):
        hits=[r["label"]==kind for r,t in samples if t["target"]["object_class"]==kind]
        summary[kind]=[sum(hits),len(hits)]
    print(run,summary)
    print([(a["sequence"],a["reason"],a.get("output_ms"),a.get("age_ms")) for a in answers])
    return dict(summary=summary,replies=answers)


if __name__=="__main__":
    result={name:check(Path("."),Path(name)) for name in sys.argv[1:]}
    Path("online-results.json").write_text(json.dumps(result,indent=2)+"\n")
