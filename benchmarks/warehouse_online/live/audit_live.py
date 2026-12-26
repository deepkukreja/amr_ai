"""Post-run only. Check identity using Gazebo poses withheld from the consumer."""
from pathlib import Path
import json,hashlib,sys,wave,statistics

def audit(name):
    root=Path('live')/name
    d=json.loads((root/'receipt.json').read_bytes())
    truth=json.loads((root/'truth.json').read_bytes())
    frames=d['frames']
    assert len(frames)==35 and not d['exit'] and not d['motion_requests']
    rows={}
    times=[]
    def target(key):
        return truth[key+'.png']['target']
    for i,e in enumerate(frames):
        f,r=e['frame'],e['row']
        assert f['rgb_ns']==f['lidar_ns']==f['depth_ns']==r['source_ns']==(10+i)*100000000
        assert f['bound']==r['due'] and (not times or times[-1]<r['due'])
        for folder,ext in [('scenes','.png'),('depth','.npy'),('lidar','.npz')]:
            p=root/folder/(r['stem']+ext)
            assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256'][p.name]
        times.append(r['due'])
        rows[r['stem']]=r
    xs=[truth[k+'.png']['rig']['xyz'][0] for k in rows]
    assert 1.06<xs[-1]-xs[0]<1.11
    seen=set()
    out=[]
    for r in d['replies']:
        o=rows[r['origin']]
        identity=target(o['stem'])['identity']
        chunks=r['chunks']
        if chunks:
            assert identity and o['label']==target(o['stem'])['object_class']
            if o['label']!=r['prediction']['label']:
                assert o['label']=='unknown obstruction' and r['text']=='Obstruction.'
                support=[rows[k] for k in r['generic_support']]
                assert len(support)==4 and support[-1]['due']<=chunks[0][0]
                assert all(b['source_ns']-a['source_ns']==100000000 for a,b in zip(support,support[1:]))
                assert all(x['track_id']==o['track_id'] and x['label']==o['label'] and x['state']=='occupied'
                           and x['evidence']['surfaces']==1 and x['evidence']['support']>=3 for x in support)
            assert o['track_id'] not in seen
            seen.add(o['track_id'])
            p=root/(o['stem']+'.wav')
            assert hashlib.sha256(p.read_bytes()).hexdigest()==r['sha']
            with wave.open(str(p)) as w:
                pcm=w.readframes(w.getnframes())
            a,b=r['trim']
            assert not any(pcm[:2*a]+pcm[2*b:])
        for t,key,age,size in chunks:
            x=rows[key]
            assert 0<=age==t-x['due']<=250000000 and 0<size<=r['rate']//50*2
            assert x['state']=='occupied' and x['source_ns']>o['source_ns']
            assert all(x[k]==o[k] for k in ['session','sequence','track_id','label'])
            assert target(key)['identity']==identity
        if r['status']=='finished':
            assert identity and chunks
            assert all(x['track_id']==o['track_id'] and x['label']==o['label'] and x['state']=='occupied'
                       for x in rows.values() if o['due']<=x['due']<=chunks[-1][0]-chunks[-1][2])
            assert chunks and sum(c[3] for c in chunks)==2*(b-a)
            assert r['end']-chunks[0][0]>=(b-a)*1e9/r['rate']-1000000
            after=next((k for k,x in rows.items() if x['due']>=r['end']),None)
            assert after and all(target(k)['identity']==identity for k,x in rows.items() if o['due']<=x['due']<=rows[after]['due']), (name,identity,after)
        first=next(x['due'] for k,x in rows.items() if target(k)['identity']==identity)
        out.append(dict(first_visible_to_finish_ms=(r['end']-first)/1e6 if 'end' in r else None,identity=identity,status=r['status'],chunks=len(chunks),qwen_ms=r['prediction']['ms'],onset_ms=r.get('onset_ms'),finish_ms=r.get('finish_ms'),text=r.get('text')))
    if 'hold' in name:
        assert target(d['replies'][0]['replacement_seen'])['identity']!=out[0]['identity']
        assert out[0]['status']=='lost' and not out[0]['chunks']
    return dict(receipt_sha256=hashlib.sha256((root/'receipt.json').read_bytes()).hexdigest(),run=name,travel_m=xs[-1]-xs[0],wall_hz=34e9/(times[-1]-times[0]),max_age_ms=max(x['age_ms'] for x in rows.values()),replies=out)
if __name__=='__main__':
    assert __debug__
    results=[audit(arg) for arg in sys.argv[1:]]
    print(json.dumps(results,indent=2))
