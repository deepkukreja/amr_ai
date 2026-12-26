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
def _decode(im,roi,top,bottom,margin):
 x,y,X,Y=roi
 w,h=X-x,Y-y
 crop=im[y+round(top*h):y+round(bottom*h),x+round(margin*w):X-round(margin*w)]
 if not crop.size:return "",0
 inp=cv2.resize(crop,(128,48),interpolation=cv2.INTER_CUBIC).astype(np.float32)/127.5-1
 a=engine.run(None,{engine.get_inputs()[0].name:inp.transpose(2,0,1)[None]})[0][0]
 ids=a.argmax(axis=1)
 hits=[(chars[c],a[i,c]) for i,c in enumerate(ids) if c and (not i or ids[i-1]!=c)]
 # Ignore OCR spacing only. Every printed character must pass the gate.
 hits=[(k,v) for k,v in hits if not k.isspace()]
 return "".join(k for k,v in hits),float(min((v for k,v in hits),default=0))

def read(im,roi):
    # Retry only on this same frame. Never borrow characters from another read.
    for bounds in ((.31,.61,.07), (.29,.63,.02)):
        code, confidence = _decode(im,roi,*bounds)
        if confidence >= .95 and re.fullmatch(r"[A-Z]{2}[0-9]{2}",code):
            return code, confidence
    return "", 0.0
