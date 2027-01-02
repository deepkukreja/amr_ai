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

def _read(im,roi,suffix,whole=None):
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
        if whole is not None:whole.append(hits)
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
        digits,q=suffix
        if not digits:
            return '',0.
    for hits in reads:
        if any(k.isdigit() and k!=d and v>=.95 for (k,v),d in zip(hits[2:],digits)):
            return '',0.
    return prefix+digits,min(confidence,q)

def _feature(mask, sigma=1.3):
    # Compare stroke layout, retaining aspect ratio as a separate sanity check.
    a=cv2.resize(mask.astype(np.float32),(20,24),interpolation=cv2.INTER_LINEAR)
    a=cv2.GaussianBlur(a,(7,7),sigma).ravel()
    return a/max(float(np.linalg.norm(a)),1.e-8)

def _templates():
    from PIL import ImageFont
    from matplotlib import get_data_path
    path=Path(get_data_path())/'fonts/ttf/DejaVuSans-Bold.ttf'
    bank=[]
    for size in range(14,29):
        font=ImageFont.truetype(str(path),size)
        for digit in '0123456789':
            bitmap=font.getmask(digit,mode='1')
            a=np.array(bitmap,dtype=np.uint8).reshape(bitmap.size[::-1])
            x,y,w,h=cv2.boundingRect(a)
            bank.append(_feature(a[y:y+h,x:x+w]>0))
    return np.stack(bank).reshape(-1,10,480)

_BANK=_templates()

def _legacy_digits(im,roi):
    """Digit-only stroke similarity. Does not establish the prefix or issue an ID."""
    if im is None or len(roi)!=4:
        return '',0.
    x,y,X,Y=roi
    if not (0<=x<X<=im.shape[1] and 0<=y<Y<=im.shape[0]):
        return '',0.
    h=Y-y
    band=im[y+round(.37*h):Y-round(.37*h),x:X]
    if not band.size:
        return '',0.
    gray=cv2.cvtColor(band,cv2.COLOR_BGR2GRAY)
    if int(gray.max())-int(gray.min())<60:
        return '',0.
    ink=(gray<gray.max()*.45).astype(np.uint8)
    stats=cv2.connectedComponentsWithStats(ink)[2][1:]
    parts=sorted((a,b,w,k) for a,b,w,k,_ in stats if k>=len(band)*.4)
    if len(parts) not in (3,4) or any(a[0]+a[2]>=b[0] for a,b in zip(parts,parts[1:])):
        return '',0.
    if len(parts)==3 and parts[0][2]<1.15*parts[0][3]:
        return "",0.
    if parts[-2][0]<.30*(X-x) or parts[-1][0]+parts[-1][2]>=X-x:
        return '',0.
    result=''
    score=1.
    for a,b,w,k in parts[-2:]:
        if b==0 or b+k>=len(gray) or not .30<=w/k<=1.10 or k<9:
            return '',0.
        feature=_feature(ink[b:b+k,a:a+w])
        sims=np.einsum('ijk,k->ij',_BANK,feature).max(axis=0)
        second,best=np.argsort(sims)[-2:]
        if sims[best]<.95 or sims[best]-sims[second]<.025:
            return '',0.
        result+=str(best)
        score=min(score,float(sims[best]))
    return result,score


# A separate mixed alphabet bank lets digits compete against letters at
# every position. No positional substitution or reuse across observations.
_ALPHABET='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
def _mixed_bank(sigma=1.3):
    from PIL import ImageFont
    from matplotlib import get_data_path
    path=Path(get_data_path())/'fonts/ttf/DejaVuSans-Bold.ttf'
    features=[]
    aspects=[]
    for size in range(14,29):
        font=ImageFont.truetype(str(path),size)
        for char in _ALPHABET:
            bitmap=font.getmask(char,mode='1')
            mask=np.array(bitmap,dtype=np.uint8).reshape(bitmap.size[::-1])
            x,y,w,h=cv2.boundingRect(mask)
            features.append(_feature(mask[y:y+h,x:x+w]>0,sigma))
            aspects.append(w/h)
    return np.stack(features).reshape(15,-1,480),np.array(aspects).reshape(15,-1)
_MIXED,_ASPECT=_mixed_bank()
_FINE,_=_mixed_bank(.65)

def _components(im,roi):
    x,y,X,Y=roi
    pad=round(.37*(Y-y))
    band=im[y+pad:Y-pad,x:X]
    if not band.size:return []
    gray=cv2.cvtColor(band,cv2.COLOR_BGR2GRAY)
    if np.ptp(gray)<60:return []
    n,labels,stats,_=cv2.connectedComponentsWithStats((gray<gray.max()*.45).astype(np.uint8))
    if n!=5:return []
    parts=[]
    for i,(a,b,w,h,_) in enumerate(stats[1:],1):
        if a<=0 or a+w>=X-x or b<=0 or b+h>=len(gray) or h<max(9,.4*len(gray)):return []
        parts.append((int(a),int(a+w),labels[b:b+h,a:a+w]==i))
    parts.sort(key=lambda p:p[0])
    if any(p[1]>q[0] for p,q in zip(parts,parts[1:])):return []
    return parts

def _rank(mask,bank=_MIXED,sigma=1.3):
    h,w=mask.shape
    sims=np.einsum('ijk,k->ij',bank,_feature(mask,sigma))
    scores=(sims*np.exp(-2*np.log(_ASPECT/(w/h))**2)).max(axis=0)
    second,best=np.argsort(scores)[-2:]
    return _ALPHABET[best],float(scores[best]),float(scores[best]-scores[second])

def _visual(im,roi,*,fine=False):
    parts=_components(im,roi)
    if not parts or parts[2][0]<.30*(roi[2]-roi[0]):return '',0.
    hits=[]
    for _,_,mask in parts:
        c,p,gap=_rank(mask)
        # Blur can hide narrow strokes. A fine-scale decision must agree
        # with the coarse winner and independently clear both thresholds.
        if fine and p>=.95 and gap<.025:
            alt,score,margin=_rank(mask,_FINE,.65)
            if alt!=c:
                return '',0.
            p,gap=min(p,score),margin
        if p<.95 or gap<.025:return '',0.
        hits.append((c,p))
    text,score=_score(hits)
    if not re.fullmatch('[A-Z]{2}[0-9]{2}',text):return '',0.
    return text,score

def _valid(im,roi):
    return (im is not None and roi is not None and len(roi)==4
            and 0<=roi[0]<roi[2]<=im.shape[1] and 0<=roi[1]<roi[3]<=im.shape[0])

def digits(im,roi):
    if not _valid(im,roi):return '',0.
    pair,p=_legacy_digits(im,roi)
    text,q=_visual(im,roi)
    if pair and text and pair!=text[-2:]:return '',0.
    return (pair,p) if pair else (text[-2:],q)

def _agree(text,reads):
    # A complete observation from both whole-line crops is mandatory.
    # Any confident character vetoes a contradictory visual fallback.
    if len(reads)!=2 or any(len(hits)!=4 for hits in reads):return False
    for i,char in enumerate(text):
        if any(hits[i][1]>=.95 and hits[i][0]!=char for hits in reads):return False
    return sum(all(h[i][0]==c and h[i][1]>=.95 for h in reads)
               for i,c in enumerate(text))>=2

def _original(im,roi):
    if not _valid(im,roi):return '',0.
    pair,p=_legacy_digits(im,roi)
    reads=[]
    text,score=_read(im,roi,(pair,p),reads)
    visual,q=_visual(im,roi)
    if text:
        if (pair and text[-2:]!=pair) or (visual and visual!=text):return '',0.
        return text,score
    if not visual or (pair and pair!=visual[-2:]):return '',0.
    if not _agree(visual,reads):return '',0.
    return visual,q

def _line(parts,margin,space):
 h=max(len(p) for _,_,p in parts)
 pads=[np.pad(p,((0,h-len(p)),(0,0))) for _,_,p in parts]
 gap=np.zeros((h,round(h*space)),bool)
 mask=np.hstack([pads[0],gap,pads[1],np.tile(gap,(1,5)),pads[2],gap,pads[3]])
 ph=round(h*margin)
 mask=np.pad(mask,((ph,ph),(ph,ph)))
 return cv2.resize(np.repeat((1-2*mask.astype(np.float32))[:,:,None],3,axis=2),(128,48),interpolation=cv2.INTER_CUBIC)

def _ring(mask):
    # One enclosed void, without an internal crossbar or an opening.
    n,labels=cv2.connectedComponents(np.pad(~mask,1,constant_values=True).astype(np.uint8))
    return n==3 and np.count_nonzero(labels==2)>=.13*mask.size

def read(im,roi):
    if not _valid(im,roi):return '',0.
    parts=_components(im,roi)
    # Select the representation from the observed stroke topology before
    # decoding. Never retry a rejected prediction with another representation.
    if not parts or not all(_ring(p) for _,_,p in parts[-2:]):
        return _original(im,roi)
    text,q=_visual(im,roi,fine=True)
    if not text:return '',0.
    suffix,_=_legacy_digits(im,roi)
    if suffix and suffix!=text[-2:]:return '',0.
    # Preserve stroke resolution for a narrow leading glyph. Select both
    # layouts from geometry before evaluating any whole-line OCR output.
    narrow=parts[1][2].shape[1]<.45*len(parts[1][2])
    widths=[mask.shape[1] for _,_,mask in parts]
    if narrow:
        layouts=((.15,.20),(.20,.25))
    elif min(widths)>=.8*max(widths):
        layouts=((.20,.20),(.25,.25))
    else:
        layouts=((.30,.20),(.40,.15))
    views=np.stack([_line(parts,*layout) for layout in layouts])
    reads=[_hits(a) for a in _infer(views)]
    if not _agree(text,reads):return '',0.
    return text,q
