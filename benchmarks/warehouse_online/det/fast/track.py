"""Offline, single corridor target. Source-time continuity only, no safety authority."""
import io
import argparse, hashlib, json, time
from pathlib import Path
import numpy as np
import cv2
from geometry import evaluate
from specialist import detect
from panel import carton

ROOT=Path(__file__).resolve().parents[1]
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

class Tracker:
    def __init__(self,session):
        self.session=session
        self.n=0
        self.prev=None
        self.last={}

    def step(self,f,g,signature=None,label=None):
        t=f['rgb_ns']
        seq=f['sequence']
        row=dict(session=self.session,stem=f['stem'],sequence=seq,source_ns=t,
                 state=g['state'],track_id=None,label=None,object_class=None,x_m=None,y_m=None,
                 evidence=g,continuity='reset',reason=g.get('reason',g['state']))
        prev=self.prev
        self.prev=None
        if type(t)!=int or t<=self.last.get(seq,0):
            row.update(state='unverified',reason='stale')
            return row
        self.last[seq]=t
        if g['state']!='occupied':
            return row
        row.update(x_m=g['x_m'],y_m=g['y_m'])
        if signature is None or g.get('ambiguous'):
            row.update(continuity='ambiguous',reason='ambiguous')
            return row
        reason='acquired'
        if prev and prev[0]['sequence']==seq:
            old,sig,idx=prev
            dt=(t-old['source_ns'])*1e-9
            dx=g['x_m']-old['x_m']
            dy=g['y_m']-old['y_m']
            change=float(np.mean(np.abs(signature-sig)))
            row.update(dx_m=dx,dy_m=dy,appearance_delta=change)
            if dt>.25 or f['index']!=idx+1:reason='gap'
            elif abs(dx)>.07+1.3*dt or abs(dy)>.07+2*dt:reason='position_switch'
            elif label!=old['label'] or change>35:reason='appearance_switch'
            else:
                row.update(track_id=old['track_id'],continuity='continued')
                reason='consistent'
        if not row['track_id']:
            self.n+=1
            row.update(track_id=f'{self.session}:{seq}:{self.n}',continuity='new')
        row.update(label=label,object_class=label,reason=reason)
        self.prev=row,signature,f['index']
        return row

def observe(root,f,k,now,*,connected_panel=False):
    s=f['stem']
    paths=[root/d/(s+e) for d,e in [('scenes','.png'),('depth','.npy'),('lidar','.npz')]]
    # Decode exactly the bytes checked, including when using a local mirror.
    try:
        raw=[p.read_bytes() for p in paths]
    except OSError:
        return (dict(state='unverified',reason='missing or changed'),)
    for path,blob in zip(paths,raw):
        if hashlib.sha256(blob).hexdigest()!=f['sha256'].get(path.name):
            return (dict(state='unverified',reason='missing or changed'),)
    image=cv2.imdecode(np.frombuffer(raw[0],dtype=np.uint8),cv2.IMREAD_COLOR)
    z=np.load(io.BytesIO(raw[1]),allow_pickle=False)
    if image is None or image.shape[:2]!=z.shape or z.shape!=(k['height'],k['width']):
        return (dict(state='unverified',reason='shape'),)
    with np.load(io.BytesIO(raw[2]),allow_pickle=False) as scan:
        g=evaluate(z,scan['ranges'],scan['angles'],k['fx'],[f[key+'_ns'] for key in ('rgb','depth','lidar')],now,k['cx'],k['cy'])
    if g['state']!='occupied':return (g,)
    l,h=g['u']
    u=(l+h)//2
    v=g['v']
    g['y_m']=float((k['cx']-(l+h)/2)*g['x_m']/k['fx'])
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    boxes=[b for b in detect(image,hsv) if b['xyxy'][0]<=u<b['xyxy'][2] and b['xyxy'][1]<=v<b['xyxy'][3]]
    # Reject separate surfaces within the same forward corridor.
    line=z[v]
    active=(line>=.35)&(line<=3.5)&(np.abs(line*(k['cx']-np.arange(len(line)))/k['fx'])<=.5)
    cols=np.flatnonzero(active)
    parts=np.split(cols,np.flatnonzero((np.diff(cols)>4)|(np.abs(np.diff(line[cols]))>.18))+1)
    g['surfaces']=sum(len(p)>=6 for p in parts)
    g['visual_candidates']=len(boxes)
    if len(boxes)>1 or g['surfaces']!=1:
        g['ambiguous']=True
        return (g,)
    if boxes:
        a,b,c,d=boxes[0]['xyxy']
        label=boxes[0]['label']
    else:
        radius=max(4,min(v,image.shape[0]-v,(h-l)//2))
        a,b,c,d=l,v-radius,h+1,v+radius
        label='unknown obstruction'
    if label!='crate':
        faces=carton(image,z,g,hsv,connected=connected_panel)
        if len(faces)>1:
            g['ambiguous']=True
            return (g,)
        if faces:
            a,b,c,d=faces[0]
            label='box'
            g['carton_panel']=True
    g['roi']=[a,b,c,d]
    sig=cv2.resize(image[b:d,a:c],(24,24),interpolation=cv2.INTER_AREA).astype('float32')
    return g,sig,label

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--output',type=Path,default=ROOT/'det/tracks.json')
    args=cli.parse_args()
    p=ROOT/'manifest.json'
    m=json.loads(p.read_bytes())
    tracker=Tracker(sha(p))
    rows=[]
    for f in m['frames']:
        start=time.perf_counter()
        try: obs=observe(ROOT,f,m['intrinsics'],f['rgb_ns'])
        except (OSError,ValueError,KeyError,cv2.error,EOFError) as exc:
            obs=(dict(state='unverified',reason=type(exc).__name__),)
        row=tracker.step(f,*obs)
        row['wall_ms']=(time.perf_counter()-start)*1000
        rows.append(row)
    with args.output.open('x') as out:
        json.dump(dict(session=tracker.session,frames=rows),out,indent=2,allow_nan=False)
if __name__=='__main__':main()
