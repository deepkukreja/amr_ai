import sys,os,time,hashlib,json
from pathlib import Path
from importlib.metadata import version
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base/'deps'))
os.environ['OMP_NUM_THREADS']='2'
import psutil,cv2,onnxruntime
from rapidocr import RapidOCR,LangRec,OCRVersion
cv2.setNumThreads(1)
src,out=map(Path,sys.argv[1:])
files=sorted(p for p in src.rglob('*') if p.suffix.lower()=='.png')
assert files
process=psutil.Process()
rss=lambda:process.memory_info().rss
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
det=base/'ch_PP-OCRv5_mobile_det.onnx'
rec=base/'en_PP-OCRv5_rec_mobile_infer.onnx'
pins={det.name:sha(det),rec.name:sha(rec)}
assert list(pins.values())==['4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae','c3461add59bb4323ecba96a492ab75e06dda42467c9e3d0c18db5d1d21924be8']
clock=time.perf_counter
t=clock()
engine=RapidOCR(params={'Det.model_path':str(det),'Rec.model_path':str(rec),'Rec.lang_type':LangRec.EN,'Det.ocr_version':OCRVersion.PPOCRV5,'Rec.ocr_version':OCRVersion.PPOCRV5,'Global.use_cls':False,'EngineConfig.onnxruntime.intra_op_num_threads':2,'EngineConfig.onnxruntime.inter_op_num_threads':1})
load=(clock()-t)*1000
sessions=[x for x in __import__('gc').get_objects() if isinstance(x,onnxruntime.InferenceSession)]
providers=[x.get_providers() for x in sessions]
assert providers and all(p==['CPUExecutionProvider'] for p in providers),providers
data=dict(models=pins,providers=providers,versions={k:version(k) for k in ['rapidocr','onnxruntime']},load_ms=load,rss_loaded_bytes=rss(),images={})
for p in files:
 im=cv2.imread(str(p))
 h,w=im.shape[:2]
 before=rss()
 start=clock()
 r=engine(im,use_cls=False)
 ms=(clock()-start)*1000
 results=[] if r.boxes is None else [dict(polygon=b.tolist(),text=s,confidence=float(c)) for b,s,c in zip(r.boxes,r.txts,r.scores,strict=True)]
 data['images'][p.relative_to(src).as_posix()]=dict(sha256=sha(p),width=w,height=h,lines=results,elapsed_ms=ms,rss_before_bytes=before,rss_bytes=rss(),process_peak_bytes=process.memory_info().peak_wset)
 print(p.name,len(results),round(ms,1),flush=True)
with out.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
