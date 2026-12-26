"""Persistent WSL worker. Read sensor files only when the caller requests the next frame."""
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from track import Tracker, observe

root=Path(sys.argv[2])
raw=(root/"manifest.json").read_bytes()
manifest=json.loads(raw)
session=hashlib.sha256(raw).hexdigest()
frames={f["stem"]:f for f in manifest["frames"]}
tracker=Tracker(session)
print(session,flush=True)
for line in sys.stdin:
    f=frames[line.strip()]
    start=time.perf_counter_ns()
    obs=observe(root,f,manifest["intrinsics"],f["rgb_ns"])
    row=tracker.step(f,*obs)
    row["compute_ms"]=(time.perf_counter_ns()-start)/1e6
    print(json.dumps(row,allow_nan=False),flush=True)
