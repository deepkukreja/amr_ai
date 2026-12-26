"""Verify serial drain through the next confirmed OCR observation."""
from verify import check,root
import hashlib,json,sys,wave,statistics

def verify(name):
    basic=check(name)
    folder=root/name
    data=(folder/'receipt.json').read_bytes()
    log=json.loads(data)
    rows=[e['row'] for e in log['frames']]
    truth=json.loads((folder/'truth.json').read_bytes())
    unique={k:set() for k in ('left','right','rear','front')}
    for e in log['frames']:
        f=e['frame']
        assert f['bound']==min(f['bounds'].values()) and len(f['bounds'])==6
        unique['front'].add(f['sha256'][f['stem']+'.png'])
        for k,m in f['views'].items():unique[k].add(m['sha256'])
    assert all(len(frames)==35 for frames in unique.values())
    by_key={r['stem']:r for r in rows}
    def pose(row):return truth[row['stem']+'.png']
    def arrival(row):return row['due']+round(row['age_ms']*1e6)
    def ok(row,origin):
        return (row['printed']==origin['printed']==pose(row)['target']['id']
                and row['confidence']>=.95 and row['state']=='occupied'
                and all(row[k]==origin[k] for k in ('track_id','session','sequence','label')))
    results=[]
    for r in log['replies']:
        o=by_key[r['origin']]
        assert o['label']==r['prediction']['label']=='box'
        assert r['text']==' '.join(o['printed'])+'.'
        if not r['chunks']:
            assert 'hold' in name and o['printed']=='HD47' and r['last_id']=='MX82'
            assert by_key[r['replacement_seen']]['track_id']!=o['track_id']
            results.append(dict(text=r['text'],status=r['status'],blocks=0))
            continue
        assert r['status']=='finished'
        with wave.open(str(folder/(o['stem']+'.wav'))) as w:
            assert w.getframerate()==r['rate'] and w.getnchannels()==1 and w.getsampwidth()==2
            pcm=w.readframes(w.getnframes())
        a,b=r['trim']
        assert not any(pcm[:a*2]+pcm[2*b:]) and any(pcm[2*a:2*b])
        end=sent=0
        for t,key,age,n in r['chunks']:
            assert arrival(by_key[key])<=t
            assert n==min(2*(b-a)-sent,2*(r['rate']//50))
            sent+=n
            end=max(t,end)+(n//2*10**9+r['rate']-1)//r['rate']
        end=max(end,r['end'])
        after=next(x for x in rows if x['due']>=end)
        span=[x for x in rows if o['due']<=x['due']<=after['due']]
        assert all(x.get('printed') and ok(x,o) for x in span),(name,r['text'],after['stem'])
        assert all(0<arrival(y)-x['due']<=250000000 for x,y in zip(span,span[1:]))
        assert not ok(dict(after,printed='ZZ00'),o) and not ok(dict(after,track_id='new'),o)
        first=next(x['due'] for x in rows if pose(x)['target']['id']==o['printed'])
        results.append(dict(text=r['text'],status='verified',blocks=len(r['chunks']),sha=r['sha'],
                            start_ms=(r['chunks'][0][0]-first)/1e6,drain_ms=(end-first)/1e6,
                            confirm_ms=(after['due']-end)/1e6,qwen_ms=r['prediction']['ms']))
    travel=pose(rows[-1])['rig']['xyz'][0]-pose(rows[0])['rig']['xyz'][0]
    assert 1.06<travel<1.11
    return dict(run=name,receipt=hashlib.sha256(data).hexdigest(),travel=travel,
                wall_hz=34e9/(rows[-1]['due']-rows[0]['due']),median_ocr_ms=statistics.median(basic['ocr_ms']),results=results)

if __name__=='__main__':
    assert len(sys.argv)>1
    print(json.dumps([verify(n) for n in sys.argv[1:]],indent=2))
