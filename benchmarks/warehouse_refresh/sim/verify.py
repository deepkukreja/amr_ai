from pathlib import Path
import json,hashlib,numpy as np
from PIL import Image
root=Path("..")
f=json.loads((root/"manifest.json").read_text())["frames"]
a=json.loads((root/"truth.json").read_text())["images"]
assert len(f)==len(a)==155
for row in f:
 stem=row["stem"]
 for sub,ext in zip(("scenes","depth","lidar"),(".png",".npy",".npz")):
  p=root/sub/(stem+ext)
  assert hashlib.sha256(p.read_bytes()).hexdigest()==row["sha256"][p.name]
 assert row["rgb_ns"]==row["depth_ns"]==row["lidar_ns"]
 d=np.load(root/"depth"/(stem+".npy"))
 s=np.load(root/"lidar"/(stem+".npz"))
 assert d.shape==(540,960) and d.dtype==np.float32 and len(s["ranges"])==721
 assert abs(d[270,480]-s["ranges"][360])<.01
 x=s["ranges"]*np.cos(s["angles"])
 y=s["ranges"]*np.sin(s["angles"])
 n=int(((x>=.35)&(x<=3.5)&(abs(y)<=.5)).sum())
 print(stem,n,a[stem+".png"]["present"],round(a[stem+".png"]["rig"]["xyz"][0],3))
 assert bool(n)==a[stem+".png"]["present"]
for j in range(5):
 group=[r for r in f if r["sequence"]==f"s{j}"]
 assert [v["rgb_ns"] for v in group]==list(range(1000000000,4000000001,100000000))
 values=[a[v["stem"]+".png"] for v in group]
 assert all(abs(x["rig"]["source_ns"]-v["rgb_ns"])<15000000 for v,x in zip(group,values))
 travel=values[-1]["rig"]["xyz"][0]-values[0]["rig"]["xyz"][0]
 assert abs(travel-.96)<.01
 print("sequence",j,travel,[(group[k]["rgb_ns"]/1e9,x["target"]["identity"],group[k]["stem"]) for k,x in enumerate(values) if k==0 or x["target"]!=values[k-1]["target"]])
