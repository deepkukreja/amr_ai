"""Withheld Gazebo pose check of every 20 ms silent submission, including serial drain."""
import hashlib,json,statistics as st,sys,wave
from pathlib import Path
if not __debug__: raise RuntimeError("Assertions required")
root=Path(__file__).parent
def check(name):
 p=root/name
 d=json.loads((p/"receipt.json").read_bytes())
 truth=json.loads((p/"truth.json").read_bytes())
 def target(k):return truth[k+".png"]["target"]["id"]
 rows={}
 for i,pair in enumerate(d["frames"]):
  f,x=pair["frame"],pair["row"]
  k=f["stem"]
  assert k==x["stem"] and f["rgb_ns"]==f["lidar_ns"]==f["depth_ns"]==x["source_ns"]==(10+i)*100000000
  assert x["due"]==f["bound"] and set(f["views"])=={"left","right","rear"}
  for folder,ext in (("scenes",".png"),("lidar",".npz"),("depth",".npy")):
   assert hashlib.sha256((p/folder/(k+ext)).read_bytes()).hexdigest()==f["sha256"][k+ext]
  for folder,m in f["views"].items():
   assert m["source_ns"]==x["source_ns"] and hashlib.sha256((p/folder/(k+".rgb")).read_bytes()).hexdigest()==m["sha256"]
  if x.get("printed"):assert x["printed"]==target(k)
  rows[k]=x
 assert len(rows)==35 and not d["motion_requests"] and d["exit"]==0
 assert all(a["due"]<b["due"] for a,b in zip(rows.values(),list(rows.values())[1:]))
 report=[]
 for r in d["replies"]:
  o=rows[r["origin"]]
  if o["label"]!="box":continue
  label=target(o["stem"])
  guarded="base" not in name
  if guarded:
   assert r["printed"]==label and r["text"]==" ".join(label)+"."
  end=0
  for t,key,age,n in r["chunks"]:
   x=rows[key]
   assert 0<=age==t-x["due"]<=250000000 and x["source_ns"]>o["source_ns"]
   assert x["track_id"]==o["track_id"] and x["label"]==o["label"]
   if guarded:assert x["printed"]==label and x["confidence"]>=.95
   assert target(key)==label
   end=max(t,end)+(n//2*10**9+r["rate"]-1)//r["rate"]
  after=None
  if end:
   assert hashlib.sha256((p/(o["stem"]+".wav")).read_bytes()).hexdigest()==r["sha"]
   after=next((x for x in rows.values() if x["due"]>=max(end,r.get("end",0))),None)
   assert after and all(target(k)==label for k,x in rows.items() if o["due"]<=x["due"]<=after["due"])
   if r["status"]=="finished":
    assert sum(c[-1] for c in r["chunks"])==2*(r["trim"][1]-r["trim"][0])
  if "hold" in name and label=="HD47":
   assert not end and r["last_id"]=="MX82" and r["status"]=="id_changed_or_unreadable"
  invalid=[]
  if guarded and after:
   for k,x in rows.items():
    if o["due"]<=x["due"]<=after["due"]:
     if (any(x[field]!=o[field] for field in ("session","sequence","track_id","label"))
         or x["state"]!="occupied" or x.get("printed")!=label
         or not .95<=x.get("confidence",0)<=1):
      invalid.append(dict(stem=k,relative_ms=(x["due"]-max(end,r.get("end",0)))/1e6,
                          printed=x.get("printed"),same_track=x["track_id"]==o["track_id"]))
  strict=bool(after and r["status"]=="finished" and not invalid) if guarded else None
  report.append(dict(strict_completion=strict,invalid_observations=invalid,id=label,status=r["status"],blocks=len(r["chunks"]),onset_ms=r.get("onset_ms"),qwen_ms=r["prediction"]["ms"],finish_ms=r.get("finish_ms"),post_drain_source_ns=after and after["source_ns"]))
 reads=[x["ocr_ms"] for x in rows.values() if "ocr_ms" in x]
 assert [x["id"] for x in report]==["HD47","MX82"]
 return dict(replies=report,ocr_ms=reads)
if __name__=="__main__":
 out={name:check(name) for name in sys.argv[1:]}
 assert out
 print(json.dumps(out,indent=2))
