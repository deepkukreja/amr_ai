"""CPU-only YOLOE text prompts. Run from WSL with the AMR venv."""
import os
os.environ.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="4", MKL_NUM_THREADS="4", YOLO_AUTOINSTALL="false")
import hashlib, json, resource, sys
from pathlib import Path
from time import perf_counter as clock
start=clock()
os.chdir(Path(__file__).resolve().parent)
import torch, ultralytics, psutil
from ultralytics import YOLOE
torch.set_num_threads(4)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
def rss():
    return psutil.Process().memory_info().rss
labels=["cardboard box","plastic bin","pallet","person","cart","forklift","unknown object"]
weights=Path("yoloe-26s-seg.pt")
model=YOLOE(str(weights)).to("cpu")
pe=model.get_text_pe(labels)
model.set_classes(labels,pe)
opts=dict(device="cpu",conf=.25,iou=.7,imgsz=640,verbose=False,save=False)
data=dict(labels=labels,settings=opts,threads=4,torch=torch.__version__,ultralytics=ultralytics.__version__,
          init_s=clock()-start,weights={p.name:sha(p) for p in (weights,Path("mobileclip2_b.ts"))},
          embeddings_sha256=hashlib.sha256(pe.detach().cpu().numpy().tobytes()).hexdigest(),
          script_sha256=sha(Path("run.py")),init_rss_bytes=rss(),images=[])
for path in sorted(Path("../scenes").rglob("*.png")):
    digest=sha(path)
    t=clock()
    r=model.predict(str(path),**opts)[0]
    boxes=[dict(label=labels[int(i)],score=s,xyxy=b) for b,s,i in zip(r.boxes.xyxy.tolist(),r.boxes.conf.tolist(),r.boxes.cls.tolist(),strict=True)]
    data["images"].append(dict(image=str(path.relative_to("../scenes")),sha256=digest,hw=r.orig_shape,
        wall_ms=(clock()-t)*1000,speed_ms=r.speed,rss_bytes=rss(),peak_rss_bytes=peak(),boxes=boxes))
data.update(peak_rss_bytes=peak(),total_s=clock()-start)
out=Path(sys.argv[1])
with out.open("x") as f:
    json.dump(data,f,indent=2)
print(data["weights"],len(data["images"]),data["peak_rss_bytes"])
