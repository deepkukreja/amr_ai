"""Offline CPU OCR on original tracked face panels. No truth, phrases or control."""
from pathlib import Path
import hashlib,json,re,sys,time
import cv2

PIN='c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8'

def engine(base,threads):
    sys.path.insert(0,str(base/'deps'))
    from rapidocr import RapidOCR,LangRec,OCRVersion
    rec=base/'en_PP-OCRv5_rec_mobile_infer.onnx'
    det=base/'ch_PP-OCRv5_mobile_det.onnx'
    assert hashlib.sha256(rec.read_bytes()).hexdigest()==PIN
    assert hashlib.sha256(det.read_bytes()).hexdigest()=='4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae'
    reader=RapidOCR(params={'Det.model_path':str(det),'Rec.model_path':str(rec),'Rec.lang_type':LangRec.EN,
        'Det.ocr_version':OCRVersion.PPOCRV5,'Rec.ocr_version':OCRVersion.PPOCRV5,'Global.use_cls':False,
        'EngineConfig.onnxruntime.intra_op_num_threads':threads,'EngineConfig.onnxruntime.inter_op_num_threads':1})

    reader.text_rec.rec_image_shape=(3,48,144)
    return reader

def gate(prev,x):
    if not prev or not x['candidate'] or x['candidate']!=prev['candidate']:return None
    if not x['track_id'] or x['track_id']!=prev['track_id'] or x['continuity']!='continued':return None
    if x['stamp']-prev['stamp']!=100000000 or not 0<x['due']-prev['due']<=250000000:return None
    if not all(0<=f['age']<=250 for f in (prev,x)):return None
    return x['candidate']

def evaluate(root,ocr):
    raw=(root/'receipt.json').read_bytes()
    frames=[]
    for e in json.loads(raw)['frames']:
        r=e['row']
        g=r['evidence']
        x=dict(stem=r['stem'],track_id=r['track_id'],stamp=r['source_ns'],due=r['due'],
               continuity=r['continuity'],candidate=None,age=r['age_ms'])
        if r['state']=='occupied' and r['label']=='box' and g.get('carton_panel') and r['track_id']:
            t=time.perf_counter()
            path=root/'scenes'/(r['stem']+'.png')
            assert hashlib.sha256(path.read_bytes()).hexdigest()==e['frame']['sha256'][path.name]
            a,b,c,d=g['roi']
            h=(d-b)//3
            crop=cv2.imread(str(path))[b+h:d-h,a:c]
            res=ocr.recognize_txt([crop])
            ms=(time.perf_counter()-t)*1000
            text=res.txts[0] if res.txts else ''
            score=float(res.scores[0]) if res.scores else 0
            x.update(raw=text,confidence=score,ms=ms,age=x['age']+ms)
            if score>=.95 and re.fullmatch('[A-Z]{2}[0-9]{2}',text):x['candidate']=text
        x['confirmed']=gate(frames[-1] if frames else None,x)
        frames.append(x)
    return dict(run=root.name,receipt=hashlib.sha256(raw).hexdigest(),frames=frames)

if __name__=='__main__':
    if not __debug__:raise SystemExit('enable assertions')
    cv2.setNumThreads(1)
    threads=int(sys.argv[3])
    assert threads in (1,2) and len(sys.argv)>4
    model=engine(Path(sys.argv[1]).resolve(),threads)
    data=[evaluate(Path('live')/arg,model) for arg in sys.argv[4:]]
    with open(sys.argv[2],'x') as out:json.dump(dict(pin=PIN,threads=threads,runs=data),out,indent=2)
