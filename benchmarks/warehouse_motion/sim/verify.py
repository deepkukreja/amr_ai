from pathlib import Path
import json,hashlib,numpy as np
from PIL import Image
root=Path("..")
f=json.loads((root/"manifest.json").read_text())["frames"]
a=json.loads((root/"truth.json").read_text())["images"]
assert len(f)==len(a)==16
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
