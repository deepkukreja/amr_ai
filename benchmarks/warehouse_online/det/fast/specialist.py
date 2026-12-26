"""Static Gazebo specialist. Score is contour solidity, not probability."""
import time,os
start=time.perf_counter()
import cv2,numpy as np,json,sys,hashlib,resource,psutil
from pathlib import Path
cv2.setNumThreads(1)
def rss():return psutil.Process().memory_info().rss
def peak():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
def detect(img,hsv=None):
    H,W=img.shape[:2]
    if hsv is None:
        hsv=cv2.cvtColor(img,cv2.COLOR_BGR2HSV)
    out=[]
    for lo,hi in [(0,5),(6,21),(22,38),(39,88),(89,150),(151,179)]:
        mask=cv2.inRange(hsv,(lo,80,45),(hi,255,255))
        mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((7,7),np.uint8))
        for c in cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(c)
            area=cv2.contourArea(c)
            if area<.009*H*W or h<.20*H or not .32<w/h<1.45:continue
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
