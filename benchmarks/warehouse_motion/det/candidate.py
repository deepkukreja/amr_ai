"""Static Gazebo specialist. Score is contour solidity, not probability."""
import time,os
start=time.perf_counter()
import cv2,numpy as np,json,sys,hashlib,resource,psutil
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
cv2.setNumThreads(1)
def rss():return psutil.Process().memory_info().rss
def peak():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
def detect(img):
    H,W=img.shape[:2]
    hsv=cv2.cvtColor(img,cv2.COLOR_BGR2HSV)
    out=[]
    for lo,hi in [(0,5),(6,21),(22,38),(39,88),(89,150),(151,179)]:
        mask=cv2.inRange(hsv,(lo,80,45),(hi,255,255))
        mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((35,35),np.uint8))
        for c in cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(c)
            area=cv2.contourArea(c)
            if y+h<.48*H or area<.009*H*W or h<.20*H or not .32<w/h<1.45:continue
            fill=area/(w*h)
            if fill<.49 or w/h<.55:continue
            sat=hsv[y:y+h,x:x+w,1]
            label="unknown obstruction"
            if fill>.79:
                # Only assign container semantics with a central neutral label panel.
                panel=sat[int(.4*h):int(.56*h),int(.25*w):int(.75*w)]
                if np.mean(panel<55)>.6:
                    label="box" if np.median(sat)<160 else "crate"
            out.append(dict(label=label,score=area/cv2.contourArea(cv2.convexHull(c)),xyxy=[x,y,x+w,y+h]))
    return sorted(out,key=lambda b:b['xyxy'])
data=dict(labels=['box','crate','unknown obstruction'],settings=dict(device='cpu',method='static HSV contours',score='solidity'),threads=1,weights={},script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),opencv=cv2.__version__,init_s=time.perf_counter()-start,init_rss_bytes=rss(),images=[])
root=Path('../../vision-ab/scenes' if '--static' in sys.argv else '../scenes')
for p in sorted(root.glob('*.png')):
    digest=hashlib.sha256(p.read_bytes()).hexdigest()
    t=time.perf_counter()
    img=cv2.imread(str(p))
    a=time.perf_counter()
    boxes=detect(img)
    end=time.perf_counter()
    data['images'].append(dict(image=p.name,sha256=digest,hw=img.shape[:2],wall_ms=(end-t)*1000,speed_ms=dict(inference=(end-a)*1000),rss_bytes=rss(),peak_rss_bytes=peak(),boxes=boxes))
data.update(peak_rss_bytes=peak(),total_s=time.perf_counter()-start)
with open(sys.argv[1],'x') as f:json.dump(data,f,indent=2)
