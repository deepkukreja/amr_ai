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
 if not crop.size:return []
 inp=cv2.resize(crop,(128,48),interpolation=cv2.INTER_CUBIC).astype(np.float32)/127.5-1
 return _hits(_infer(inp[None])[0])

def _infer(batch):
 return engine.run(None,{engine.get_inputs()[0].name:batch.transpose(0,3,1,2)})[0]

def _hits(a):
 ids=a.argmax(axis=1)
 hits=[(chars[c],a[i,c]) for i,c in enumerate(ids) if c and (not i or ids[i-1]!=c)]
 # Ignore OCR spacing only. Every printed character must pass the gate.
 hits=[(k,v) for k,v in hits if not k.isspace()]
 return hits


def _score(hits):
    return ''.join(k for k,_ in hits), float(min((v for _,v in hits),default=0))

def _numeric_pair(im,roi):
    # The warehouse panel is centered in the ROI. Exclude the letter strokes.
    x,y,X,Y=roi
    w,h=X-x,Y-y
    # Use a measurable gap before the third component on narrow prefixes.
    # If glyphs touch, keep the original panel split and its two crop votes.
    band=im[y+round(.38*h):Y-round(.38*h),x:X]
    if not band.size:
        return '',0.
    gray=cv2.cvtColor(band,cv2.COLOR_BGR2GRAY)
    ink=(gray < .45*gray.max()).astype(np.uint8)
    stats=cv2.connectedComponentsWithStats(ink)[2][1:]
    parts=sorted((int(a),int(a+b)) for a,_,b,height,_ in stats if height>=.45*len(gray))
    left,right=round(.52*w),w-round(.07*w)
    tops=(.34,.38)
    if len(parts)==4 and .30*w<=parts[2][0]<left and parts[1][1]<parts[2][0]:
        left=max(parts[1][1],parts[2][0]-max(1,round(.01*w)))
        right=min(w,parts[3][1]+round(.12*w))
        tops=(.34,.36)
    crops=[]
    for top in tops:
        crop=im[y+round(top*h):Y-round(top*h),x+left:x+right]
        if not crop.size:
            return '',0.
        crops.append(cv2.resize(crop,(48,48),interpolation=cv2.INTER_CUBIC))
    predictions=_infer(np.stack(crops).astype(np.float32)/127.5-1)
    (a,p),(b,q)=(_score(_hits(row)) for row in predictions)
    if a==b and re.fullmatch('[0-9]{2}',a) and min(p,q)>=.95:
        return a,min(p,q)
    return '',0.

def read(im,roi):
    if im is None or len(roi)!=4:
        return '',0.
    x,y,X,Y=roi
    if not (0<=x<X<=im.shape[1] and 0<=y<Y<=im.shape[0]):
        return '',0.
    reads=[]
    for bounds in ((.31,.61,.07),(.29,.63,.02)):
        hits=_decode(im,roi,*bounds)
        text,score=_score(hits)
        if score>=.95 and re.fullmatch('[A-Z]{2}[0-9]{2}',text):
            return text,score
        reads.append(hits)
    # Both full reads must support the prefix. Never substitute a lookalike
    # or reuse earlier frames. Reject fully confident out-of-format strings.
    prefix,confidence=_score(reads[0][:2])
    if not re.fullmatch('[A-Z]{2}',prefix):
        return '',0.
    votes=[]
    for hits in reads:
        letters,p=_score(hits[:2])
        if len(hits)!=4 or letters!=prefix or _score(hits)[1]>=.95:
            return '',0.
        if p>=.95:
            votes.append(p)
    if len(votes)==1:
        extra=_decode(im,roi,.32,.62,.05)
        letters,p=_score(extra[:2])
        if len(extra)==4 and letters==prefix and p>=.95 and _score(extra)[1]<.95:
            votes.append(p)
            reads.append(extra)
    if len(votes)!=2:
        return '',0.
    confidence=min(votes)
    digits,q=_numeric_pair(im,roi)
    if not digits:
        return '',0.
    for hits in reads:
        if any(k.isdigit() and k!=d and v>=.95 for (k,v),d in zip(hits[2:],digits)):
            return '',0.
    return prefix+digits,min(confidence,q)
