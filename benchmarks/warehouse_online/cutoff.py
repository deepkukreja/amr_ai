"""Virtual 20 ms player using logged perception completion times. No audio device."""
import json
from pathlib import Path
import sys
import wave

def allowed(origin, row, age):
    return (0 <= age <= 250_000_000 and row["state"]=="occupied" and origin["track_id"]
            and all(origin[k]==row[k] for k in ("session","sequence","track_id","label")))

def simulate(run):
    results=[]
    for p in sorted(Path(run).glob("s*.json")):
        data=json.loads(p.read_bytes())
        for result in data["replies"]:
            r=result.get("receipt",{})
            if not r.get("submitted"):
                continue
            t=r["dispatch_ns"]
            origin=r["origin"]
            future=iter(e for e in data["frames"] if e["row"]["source_ns"]>r["latest"]["source_ns"])
            event=next(future,None)
            row=r["latest"]
            due=next(e["due"] for e in data["frames"] if e["row"]==row)
            reason="finished"
            with wave.open(str(p.parent/p.stem/r["wav"])) as wav:
                rate=wav.getframerate()
                sent=0
                while sent<wav.getnframes():
                    now=t+sent*10**9//rate
                    while event and event["due"]+round(event["row"]["age_ms"]*1e6)<=now:
                        due,row=event["due"],event["row"]
                        event=next(future,None)
                    if not allowed(origin,row,now-due):
                        reason="expired" if now-due>250_000_000 else "track_lost"
                        break
                    n=min(rate//50,wav.getnframes()-sent)
                    assert len(wav.readframes(n))==n*wav.getsampwidth()*wav.getnchannels()
                    sent+=n
            results.append(dict(sequence=p.stem,origin=origin["stem"],stop=reason,played_virtual_ms=round(sent*1000/rate)))
    return results

if __name__=="__main__":
    out={name:simulate(name) for name in sys.argv[1:]}
    Path("cutoff-results.json").write_text(json.dumps(out,indent=2)+"\n")
    for k,v in out.items():
        print(k,[(r["sequence"],r["stop"],r["played_virtual_ms"]) for r in v])
