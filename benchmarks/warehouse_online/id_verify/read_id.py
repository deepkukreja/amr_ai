import os,sys,time,re,json,hashlib
from pathlib import Path
base=Path(__file__).resolve().parents[2]/"vision-ab"/"ocr"
sys.path.insert(0,str(base/"deps"))
import cv2,numpy as np
import onnxruntime as ort
cv2.setNumThreads(1)
rec=base/"en_PP-OCRv5_rec_mobile_infer.onnx"
opts=ort.SessionOptions()
opts.intra_op_num_threads=2
opts.inter_op_num_threads=1
engine=ort.InferenceSession(str(rec),opts,providers=["CPUExecutionProvider"])
chars=[""]+engine.get_modelmeta().custom_metadata_map["character"].splitlines()+[" "]
def read(im,roi):
 x,y,X,Y=roi
 w,h=X-x,Y-y
 crop=im[y+round(.31*h):y+round(.61*h),x+round(.07*w):X-round(.07*w)]
 if not crop.size:return "",0
 inp=cv2.resize(crop,(128,48),interpolation=cv2.INTER_CUBIC).astype(np.float32)/127.5-1
 a=engine.run(None,{engine.get_inputs()[0].name:inp.transpose(2,0,1)[None]})[0][0]
 ids=a.argmax(axis=1)
 hits=[(chars[c],a[i,c]) for i,c in enumerate(ids) if c and (not i or ids[i-1]!=c)]
 return "".join(k for k,v in hits),float(min((v for k,v in hits),default=0))
if __name__=="__main__":
 root=Path("live/quadD4")
 for f in json.loads((root/"receipt.json").read_text())["frames"]:
  r=f["row"]
  if r["label"]=="box":
   t=time.perf_counter()
   print(r["source_ns"],read(cv2.imread(str(root/"scenes"/(r["stem"]+".png"))),r["evidence"]["roi"]),round(1000*(time.perf_counter()-t),1))
