"""Same-frame speech comparison with counterbalanced order and distinct GPU primer."""
from joined import run, Warm, compare, MODEL, predict, check_model
from pathlib import Path
import json
import sys


if __name__ == "__main__":
    dest=Path(sys.argv[1])
    dest.mkdir()
    frames=json.loads(Path("independent.json").read_text())["frames"]
    objects=[f for f in frames if f["sequence"]=="s3"]
    try:
        with Warm() as worker:
            for n, fast in enumerate([False,True,True,False]):
                compare.call("generate",model=MODEL,keep_alive=0)
                predict(objects[25],"hint")
                check_model()
                name=("warm" if fast else "standard")+str(n)
                run(name,objects,2,dest,worker if fast else None)
    finally:
        compare.call("generate",model=MODEL,keep_alive=0)
