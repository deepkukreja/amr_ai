"""Development-only carton face check. Never creates geometry."""
import cv2
import numpy as np

def carton(image,z,g,hsv=None):
    if hsv is None:
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    neutral=cv2.inRange(hsv,(0,0,85),(179,42,255))
    neutral[~(np.abs(z-g['x_m'])<.09)]=0
    left,right=g['u']
    v=g['v']
    choices=[]
    for c in cv2.findContours(neutral,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv2.boundingRect(c)
        if h<12 or not 1.65<w/h<3.5 or cv2.contourArea(c)<.84*w*h:continue
        if not y-h*.45<v<y+h*1.45 or min(right,x+w)-max(left,x)<.24*min(w,right-left):continue
        if y-h<0 or y+h*2>len(z):continue
        if np.mean(hsv[y:y+h,x:x+w,2]<65)<.025:continue
        ok=True
        for row in (y-h,y+h):
            patch=hsv[row:row+h,x:x+w]
            brown=cv2.inRange(patch,(7,65,45),(25,172,230))>0
            near=np.abs(z[row:row+h,x:x+w]-g['x_m'])<.09
            if np.mean(brown & near)<.75:ok=False
        if ok:choices.append([x,y-h,x+w,y+2*h])
    return choices
