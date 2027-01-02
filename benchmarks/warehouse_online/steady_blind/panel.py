"""Development-only carton face check. Never creates geometry."""
import cv2
import numpy as np

def contact_span(z,g):
    """Extend only visual association along one current, range-supported surface."""
    if g.get("surfaces")!=1 or g.get("support",0)<3 or g.get("ambiguous"):
        return None
    left,right=g["u"]
    v=g["v"]
    if not 2<=v<len(z)-2 or not 0<=left<right<z.shape[1]:
        return None
    near=np.sum(np.abs(z[v-2:v+3]-g["x_m"])<.09,axis=0)>=4
    cols=np.flatnonzero(near)
    groups=np.split(cols,np.flatnonzero(np.diff(cols)>1)+1)
    candidates=[p for p in groups if len(p) and p[0]<=right and p[-1]>=left]
    if len(candidates)!=1:
        return None
    p=candidates[0]
    if min(right,p[-1])-max(left,p[0])+1<max(3,.5*(right-left+1)):
        return None
    return int(p[0]),int(p[-1])

def _panel_depth(z,g,mask):
    """Flatten a vertical printed plane only for the visual association test."""
    left,right=g["u"]
    v=g["v"]
    # The LiDAR corridor can clip the printed face. Only extend the
    # association window through a single connected raw-depth contact.
    span=contact_span(z,g)
    candidates=[]
    for c in cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv2.boundingRect(c)
        if h<12 or not 1.65<w/h<3.5 or cv2.contourArea(c)<.84*w*h:
            continue
        if not y-h*.45<v<y+h*1.45:
            continue
        if min(right,x+w)-max(left,x)<.24*min(w,right-left):
            if span is None:
                continue
            lo,hi=span
            if min(hi,x+w)-max(lo,x)<.24*min(w,hi-lo):
                continue
            # The raw contact must reach the actual print, even when
            # the panel center sits outside the clipped scan interval.
            if min(hi,x+w)-max(lo,x)<.24*w:
                continue
        # Inverse axial depth is affine in image column for a vertical plane.
        patch=z[y+2:y+h-2,x+2:x+w-2]
        cols=np.arange(x+2,x+w-2,dtype=float)
        values=np.median(patch,axis=0)
        if not (np.isfinite(values).all() and np.all(values>0)):
            continue
        center=cols.mean()
        du=cols-center
        inv=1./values
        slope=du.dot(inv)/du.dot(du)
        fitted=inv.mean()+slope*(np.arange(z.shape[1])-center)
        if np.any(fitted<=0):
            continue
        plane=1./fitted
        if np.mean(np.abs(patch-plane[x+2:x+w-2])<.025)<.95:
            continue
        if abs(plane[(left+right)//2]-g["x_m"])>=.09:
            continue
        # Require direct agreement on the contact strip before extending the fit.
        support=z[v-2:v+3,left:right+1]
        agreeing=np.sum(np.abs(support-plane[left:right+1])<.09,axis=0)>=4
        if np.count_nonzero(agreeing)<max(3,.5*(right-left+1)):
            continue
        if .03<abs(plane[x]-plane[x+w-1])<.30:
            candidates.append(plane)
    if len(candidates)>1:
        return None
    if not candidates:
        return z
    # Only a visual residual map. Never modify range evidence or control depth.
    return z-candidates[0].astype(np.float32)+g["x_m"]

def carton(image,z,g,hsv=None,*,connected=False):
    if hsv is None:
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    neutral=cv2.inRange(hsv,(0,0,85),(179,42,255))
    if connected:
        if not 2<=g["v"]<len(z)-2 or not 0<=g["u"][0]<g["u"][1]<z.shape[1]:
            return []
        if g.get("surfaces")!=1 or g.get("support",0)<3 or g.get("ambiguous"):
            return []
        z=_panel_depth(z,g,neutral)
        if z is None:
            return []
    neutral[~(np.abs(z-g['x_m'])<.09)]=0
    left,right=g['u']
    if connected:
        span=contact_span(z,g)
        if span is None:
            return []
        left,right=span
    v=g['v']
    choices=[]
    for c in cv2.findContours(neutral,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv2.boundingRect(c)
        if h<12 or not 1.65<w/h<3.5 or cv2.contourArea(c)<.84*w*h:continue
        if connected and not left<=x+w//2<=right:continue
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
