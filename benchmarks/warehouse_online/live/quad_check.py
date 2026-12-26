"""Challenge four-camera completion against all streams and withheld poses."""
import hashlib
import json
from pathlib import Path
import sys
import cv2
from audit_live import audit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"det"/"fast"))
from track import Tracker,observe

def verify(name):
    summary=audit(name)
    root=Path('live')/name
    d=json.loads((root/'receipt.json').read_bytes())
    truth=json.loads((root/'truth.json').read_bytes())
    rows={e['row']['stem']:e['row'] for e in d['frames']}
    tracker=Tracker(next(iter(rows.values()))['session'])
    cameras={'left','right','rear'}
    unique={k:set() for k in cameras|{'front'}}
    width,height=map(int,cv2.imread(str(next((root/'scenes').glob('*.png')))).shape[1::-1])
    assert (width,height) in ((640,360),(480,270))
    summary['front_width']=width
    for e in d['frames']:
        f,x=e['frame'],e['row']
        assert set(f['views'])==cameras and set(f['bounds'])==cameras|{'image','depth_image','scan'}
        assert min(f['bounds'].values())==x['due']
        for k,m in f['views'].items():
            raw=(root/k/(x['stem']+'.rgb')).read_bytes()
            assert len(raw)==(480*288 if width==640 else 320*192)*3 and hashlib.sha256(raw).hexdigest()==m['sha256']
            assert m['source_ns']==x['source_ns']
            unique[k].add(m['sha256'])
        unique['front'].add(f['sha256'][x['stem']+'.png'])
        obs=observe(root,f,dict(width=width,height=height,fx=width/1.6,fy=width/1.6,cx=width/2,cy=height/2),x['source_ns'])
        y=tracker.step(f,*obs)
        for k in ('state','label','track_id','continuity','session','source_ns'):
            assert x[k]==y[k],(name,k,x,y)
    summary['distinct_frames']={k:len(unique[k]) for k in sorted(unique)}
    assert min(summary['distinct_frames'].values())==35
    def identity(key):
        pose=truth[key+'.png']
        item=pose['crossing']
        if isinstance(item,list):
            ids=[i for i,p in enumerate(item) if abs(p['xyz'][1]-72)<=1.]
            assert len(ids)<=1
            return ('HD47','MX82')[ids[0]] if ids else None
        return 'crossing' if abs(item['xyz'][1]-18)<.86 else None
    complete=[]
    for r,s in zip(d['replies'],summary['replies'],strict=True):
        o=rows[r['origin']]
        obj=identity(r['origin'])
        lo,hi=o['evidence']['u']
        u,v=(lo+hi)//2,o['evidence']['v']
        radius=max(90,round((hi-lo)*.95))
        img=cv2.imread(str(root/'scenes'/(o['stem']+'.png')))
        patch=img[max(0,v-radius):v+radius,max(0,u-radius):u+radius]
        digest=hashlib.sha256(cv2.imencode('.png',cv2.resize(patch,(224,224),interpolation=cv2.INTER_AREA))[1]).hexdigest()
        assert digest==r['prediction']['input_sha']
        s.update(prediction=r['prediction']['label'],generic_support=r.get('generic_support',[]))
        if r['status']!='finished':
            assert not r['chunks'] and r['status'] in ('lost','disagreement')
            if r['status']=='lost':
                assert obj=='HD47' and identity(r['replacement_seen'])=='MX82'
            else:
                assert o['label']!=r['prediction']['label']
            continue
        assert obj and obj not in complete
        assert r['text']==('Obstruction.' if obj=='crossing' else 'Box.')
        complete.append(obj)
        end=0
        for t,key,age,n in r['chunks']:
            assert rows[key]['due']+round(rows[key]['age_ms']*1e6)<=t
            end=max(t,end)+(n//2*10**9+r['rate']-1)//r['rate']
        end=max(end,r['end'])
        final=rows[r['final_stem']]
        assert 0<=r['end']-final['due']<=250000000 and final['track_id']==o['track_id']
        after=next(x for x in rows.values() if x['due']>=end)
        def continuous(seq):
            return all(identity(x['stem'])==obj and x['state']=='occupied' and
                       x['track_id']==o['track_id'] and x['label']==o['label']
                       for x in seq)
        span=[x for x in rows.values() if o['due']<=x['due']<=after['due']]
        assert continuous(span),(name,obj,span[-1]['stem'],end)
        assert not continuous(span[:-1]+[dict(after,track_id='different')])
        first=next(x['due'] for k,x in rows.items() if identity(k)==obj)
        s.update(object_id=obj,first_to_start_ms=(r['chunks'][0][0]-first)/1e6,
                 first_to_drain_ms=(end-first)/1e6,trigger_to_drain_ms=(end-o['due'])/1e6,
                 confirmed_after_ms=(after['due']-end)/1e6)
    assert complete==(['crossing'] if name.endswith('1') else ['MX82'] if 'hold' in name else ['HD47','MX82'])
    return summary

if __name__=='__main__':
    if not __debug__ or len(sys.argv)<2: raise SystemExit('Need run names and enabled assertions')
    cv2.setNumThreads(1)
    print(json.dumps([verify(name) for name in sys.argv[1:]],indent=2))
