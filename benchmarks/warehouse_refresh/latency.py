"""Ollama paired GPU queries. No truth is read during inference."""
import base64
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
import cv2
import numpy as np
import requests

ROOT = Path(__file__).resolve().parent
for folder in ("warehouse_motion", "warehouse_vision", "vision-ab", "vision-motion"):
    sys.path.insert(0, str(ROOT.parent/folder))
import corridor
from replay import PIN, MODEL, measure
import compare

SHORT = ("Identify the central foreground obstruction. Ignore shelves and side packages. "
         "Return one digit: 1 cardboard carton, 2 plastic crate, 3 unfamiliar object, 0 empty.")
LABELS = (None, "box", "crate", "unknown obstruction")


def query(image, geo, mode, obs=None):
    start = perf_counter()
    if mode == "legacy":
        prompt = ("Sensor observations: " + json.dumps(obs, sort_keys=True) + "\n" + compare.PROMPT
                  + "Use a basic English color word. Choose a printed ID from the observations or null.")
        schema = compare.contract(obs)
        limit = 96
    else:
        prompt = SHORT
        schema = dict(type="integer", enum=[0,1,2,3])
        limit = 6
        if mode in ("named","hint"):
            prompt = ("Classify the object at the center. A taped brown shipping carton is box. "
                      "A rigid plastic container with raised edges is crate. Anything else is unknown obstruction.")
            if mode == "hint":
                prompt += " A fallible shape detector suggests " + geo["candidate"] + "."
            schema = dict(type="string",enum=list(LABELS[1:]))
            limit = 12
        if mode in ("crop","named","hint"):
            lo, hi = geo["u"]
            u = (lo+hi)//2
            v = geo["v"]
            radius = max(90, round((hi-lo)*.95))
            img = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
            patch = img[max(0,v-radius):v+radius,max(0,u-radius):u+radius]
            image = cv2.imencode(".png",cv2.resize(patch,(224,224),interpolation=cv2.INTER_AREA))[1].tobytes()
    res = compare.call("chat", model=MODEL, stream=False, think=False, format=schema,
                       options=dict(num_ctx=4096, temperature=0, seed=21, num_predict=limit),
                       messages=[dict(role="user",content=prompt,images=[base64.b64encode(image).decode()])])
    raw = res["message"]["content"]
    parsed = json.loads(raw)
    label = parsed["object_class"] if mode == "legacy" else (parsed if isinstance(parsed,str) else LABELS[int(parsed)])
    elapsed = 1000*(perf_counter()-start)
    assert res["done_reason"] == "stop"
    return dict(ms=elapsed, label=label, mode=mode, raw=raw,
                tokens=res["eval_count"], prompt=res["prompt_eval_count"],
                cached=res.get("prompt_eval_cached_count",0),
                input_sha=hashlib.sha256(image).hexdigest())


def check_model():
    model = next(m for m in requests.get(compare.URL+"ps",timeout=10).json()["models"] if m["name"]==MODEL)
    assert model["digest"] == PIN
    return model["size_vram"]


def paired(root, outfile, reverse):
    data = json.loads((root/"specialist.json").read_text())
    cases = [(k,v) for k,v in data.items() if v["geometry"]["state"]=="occupied"]
    if reverse:
        cases.reverse()
    modes = ["named","hint"] if "--classes" in sys.argv else ["legacy", "full", "crop"]
    with open(outfile,"x") as out:
        for n,mode in enumerate(modes[::-1] if reverse else modes):
            for i,(name,row) in enumerate([cases[-1]]+cases):
                image = (root/"scenes"/name).read_bytes()
                assert hashlib.sha256(image).hexdigest() == row["key"]
                geo = row["geometry"]
                mid = sum(geo["u"])/2
                labels = [b["label"] for b in row["observations"]["detector"]
                          if b["xyxy"][0] <= mid <= b["xyxy"][2] and b["xyxy"][1] <= geo["v"] <= b["xyxy"][3]]
                geo["candidate"] = labels[0] if len(labels)==1 else "unknown obstruction"
                r = query(image,row["geometry"],mode,row["observations"])
                r.update(file=name,warmup=i==0,gpu=check_model(),digest=PIN)
                print(json.dumps(r),file=out,flush=True)
                print(mode,name,round(r["ms"]),r["label"],r["cached"],flush=True)


if __name__ == "__main__":
    try:
        paired(Path(sys.argv[1]),sys.argv[2],"--reverse" in sys.argv)
    finally:
        compare.call("generate",model=MODEL,keep_alive=0)
