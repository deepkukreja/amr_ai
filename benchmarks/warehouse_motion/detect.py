"""Compare two fixed text vocabularies on identical pixels in WSL."""
import hashlib
import json
import os
from pathlib import Path
from time import perf_counter
import sys

os.environ.update(CUDA_VISIBLE_DEVICES="", OMP_NUM_THREADS="4", MKL_NUM_THREADS="4",
                  YOLO_AUTOINSTALL="false")
import torch
from ultralytics import YOLOE

torch.set_num_threads(4)
root = Path.cwd()
os.chdir(sys.argv[1])
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
pins = {"yoloe-26s-seg.pt": "48f24206bc8680d60cbbfa296b0140da849669b9515058b72f5a945142df0654",
        "mobileclip2_b.ts": "35d7f213e4d75f38514e4656ad3cb91158bd33e3805d8ac349f23b186f66982f"}
assert all(sha(Path(p)) == digest for p, digest in pins.items())
model = YOLOE("yoloe-26s-seg.pt").to("cpu")
scenes = sorted((root / "scenes").glob("*.png"))
assert scenes
(root / "det").mkdir(exist_ok=True)
vocabs = {
    "baseline": ["cardboard box", "plastic bin", "pallet", "person", "cart", "forklift", "unknown object"],
    "candidate": ["box", "carton", "crate", "plastic crate", "container", "pallet", "barrel", "traffic cone", "person", "forklift"]
}
for name, labels in vocabs.items():
    pe = model.get_text_pe(labels)
    model.set_classes(labels, pe)
    model.predictor = None
    entries = []
    for image in scenes:
        start = perf_counter()
        b = model.predict(str(image), device="cpu", conf=.25, iou=.7, imgsz=640, verbose=False, save=False)[0].boxes
        boxes = [dict(label=labels[int(i)], score=s, xyxy=v) for i,s,v in
                 zip(b.cls.tolist(), b.conf.tolist(), b.xyxy.tolist(), strict=True)]
        entries.append(dict(image=image.name, sha256=sha(image), boxes=boxes,
                            wall_ms=(perf_counter()-start)*1000))
    with (root/"det"/(sys.argv[2]+name+".json")).open("x") as f:
        json.dump(dict(weights=pins, labels=labels, images=entries), f, indent=2)
    print(name, len(entries), sum(bool(e["boxes"]) for e in entries), flush=True)
