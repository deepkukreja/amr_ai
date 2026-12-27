"""Reconstruct moving carton positions and scoring membership from simulator poses."""
from math import radians, degrees, sin, cos, dist
import json
from pathlib import Path
import sys

def check(folder,case):
    truth=json.loads((folder/"truth.json").read_bytes())
    frames=json.loads((folder/"receipt.json").read_bytes())["frames"]
    assert len(truth)==len(frames)==35
    yaw=case["yaw"]
    ranges=[[],[]]
    for index,e in enumerate(frames):
        t=truth[e["frame"]["stem"]+".png"]
        rig=t["rig"]
        stamp=e["frame"]["rgb_ns"]
        assert stamp==10**9+index*10**8
        assert abs(rig["source_ns"]-stamp)<15e6
        assert dist(rig["xyz"],[case["rig_x"]+.32*rig["source_ns"]/1e9,72,0])<.002
        assert dist(rig["q_xyzw"],[0,0,0,1])<.0001
        actual=[]
        for j,c in enumerate(t["crossing"]):
            assert abs(c["source_ns"]-stamp)<15e6
            assert dist(c["q_xyzw"],[0,0,sin(yaw/2),cos(yaw/2)])<.0001
            assert dist(c["xyz"],[2.4,72-(1.45,3.55)[j]+c["source_ns"]/1e9,.6])<.002
            x,y,z=c["xyz"]
            if abs(y-rig["xyz"][1])<=1:
                actual.append(case["ids"][j])
                ranges[j].append(x-.435*cos(yaw)-rig["xyz"][0])
        assert len(actual)<=1 and (actual or [None])[0]==t["target"]["id"]
    return dict(yaw_deg=round(degrees(yaw)),start_x=case["rig_x"],light=case["light"],
                panel_axial_m=[[round(min(xs),3),round(max(xs),3)] for xs in ranges])

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    root=Path(sys.argv[1])
    for n,v in json.loads((root/"variants.json").read_bytes()).items():
        print(n,check(root/n,v))
