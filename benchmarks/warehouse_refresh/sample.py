"""Compare short and full-output requests with identical current track evidence."""
from latency import query, check_model, MODEL, compare, PIN
import json
from pathlib import Path
import sys


def predict(f, mode):
    geo = dict(f["evidence"], candidate=f["label"])
    obs = dict(detector=[dict(label=f["label"], xyxy=geo["roi"])], printed_text=[])
    image = (Path("scenes")/(f["stem"]+".png")).read_bytes()
    return query(image,geo,mode,obs)


if __name__ == "__main__":
    rows = json.loads(Path("independent.json").read_text())["frames"]
    subset = [f for i,f in enumerate(rows) if f["track_id"] and (i%31)%5==1]
    modes = ["legacy","hint"]
    if "--reverse" in sys.argv:
        subset.reverse()
        modes.reverse()
    try:
        with open(sys.argv[1],"x") as out:
            for mode in modes:
                for i,f in enumerate([subset[-1]]+subset):
                    r=predict(f,mode)
                    r.update(file=f["stem"]+".png",candidate=f["label"],warmup=i==0,gpu=check_model(),digest=PIN)
                    print(json.dumps(r),file=out,flush=True)
                    print(mode,f["sequence"],r["candidate"],r["label"],round(r["ms"]),flush=True)
    finally:
        compare.call("generate",model=MODEL,keep_alive=0)
