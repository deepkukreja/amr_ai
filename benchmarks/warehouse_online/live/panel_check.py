"""Single worker, FIFO timing estimate. No playback and no modification to logged decisions."""
import hashlib,json,statistics,sys,re
from pathlib import Path
from panel_read import gate,PIN

def ready(seq,t,origin):
    observed=[x for x in seq if x['arrival']<=t]
    complete=[x for x in observed if x['done']<=t and 'raw' in x]
    if not complete:return None
    x=complete[-1]
    if not x['confirmed'] or not 0<=t-x['due']<=250000000:return None
    if origin!=x['track_id']:return None
    if any(y['track_id']!=origin for y in observed if y['due']>=x['due']):return None
    return x['confirmed']

def test(data):
    assert data["pin"]==PIN and data["runs"]
    out=[]
    for run in data['runs']:
        root=Path('live')/run['run']
        raw=(root/'receipt.json').read_bytes()
        assert hashlib.sha256(raw).hexdigest()==run['receipt']
        log=json.loads(raw)
        truth=json.loads((root/'truth.json').read_bytes())
        seq=run['frames']
        end=0
        prev=None
        ids=[]
        for x,e in zip(seq,log['frames'],strict=True):
            r=e['row']
            assert (r['stem'],r['due'],r['track_id'])==(x['stem'],x['due'],x['track_id'])
            assert x['stamp']==r['source_ns'] and x['continuity']==r['continuity']
            if 'raw' in x:
                assert x['ms']>0 and r['label']=='box' and r['evidence']['carton_panel']
                assert x['candidate']==(x['raw'] if x['confidence']>=.95 and re.fullmatch('[A-Z]{2}[0-9]{2}',x['raw']) else None)
            else:
                assert x['candidate'] is None
            x['arrival']=r['due']+round(r['age_ms']*1e6)
            x['done']=max(x['arrival'],end)+round(x.get('ms',0)*1e6)
            end=x['done']
            x['age']=(end-x['due'])/1e6
            x['confirmed']=gate(prev,x)
            prev=x
            actual=truth[x['stem']+'.png']['target']['id']
            if 'raw' in x:
                assert x['raw']==actual
            if x['confirmed']:
                assert x['confirmed']==actual
                ids.append(actual)
        checks=[]
        for r in log['replies']:
            origin=next(x for x in seq if x['stem']==r['origin'])
            if r['status']=='finished':
                t=r['chunks'][0][0]
                label=ready(seq,t,origin['track_id'])
                expected=truth[origin['stem']+'.png']['target']['id']
                assert label is None or label==expected
                checks.append(dict(expected=expected,at_start=label))
            if r.get('replacement_seen'):
                repl=next(x for x in seq if x['stem']==r['replacement_seen'])
                assert not ready(seq,repl['arrival'],origin['track_id'])
                assert not ready(seq,seq[-1]['done'],origin['track_id'])
        for x in seq:
            if x['confirmed']:
                assert not ready([x],x['due']+250000001,x['track_id'])
                assert not ready([x],x['done'],'wrong')
                assert not gate(x,x)
                assert not gate(x,dict(x,stamp=x['stamp']+100000000,due=x['due']+100000000,track_id='other'))
        times=[x['ms'] for x in seq if 'raw' in x]
        out.append(dict(run=run['run'],receipt=run['receipt'],eligible=len(times),confirmed_frames=len(ids),
                        median_ms=statistics.median(times) if times else None,dispatch=checks))
    return out
if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    print(json.dumps(test(json.loads(Path(sys.argv[1]).read_bytes())),indent=2))
