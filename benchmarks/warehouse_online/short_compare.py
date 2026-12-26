"""Run from vision-online with a new destination. Counterfactual duration only."""
import hashlib,json,sys,time,wave,statistics
from pathlib import Path
from collections import Counter
root=Path.cwd()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'warehouse_refresh'))
import cutoff
from warm import Warm

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def run(out):
    assert __debug__
    out.mkdir(parents=True,exist_ok=False)
    base=json.loads((root/'cutoff-results.json').read_bytes())
    report=dict(guard=sha(root/'cutoff.py'),inputs={},suppressed=[],pairs=[],motion_requests=0)
    pairs=report['pairs']
    with Warm() as worker:
        for name in ['trialA','trialFast','trialSwap']:
            src=root/name
            assert cutoff.simulate(src)==base[name]
            dst=out/name
            start=len(pairs)
            seen=set()
            for p in sorted(src.glob('s*.json')):
                report['inputs'][str(p.relative_to(root))]=sha(p)
                data=json.loads(p.read_bytes())
                (dst/p.stem).mkdir(parents=True)
                virtual=[]
                for a in data['replies']:
                    r=a.get('receipt',{})
                    assert not r.get('motion_requests')
                    if not r.get('submitted'):
                        report['suppressed'].append([name,p.stem,a['stem'],a['reason']])
                        continue
                    o=r['origin']
                    assert o['track_id'] not in seen
                    seen.add(o['track_id'])
                    text={'box':'Box.','crate':'Crate.','unknown obstruction':'Obstruction.'}[o['label']]
                    assert sha(src/p.stem/r['wav'])==r['wav_sha256']
                    wav=dst/p.stem/(o['stem']+'.wav')
                    t=time.perf_counter()
                    worker.render(wav,text)
                    render=(time.perf_counter()-t)*1000
                    with wave.open(str(wav)) as w:
                        duration=w.getnframes()*1000/w.getframerate()
                    due=next(f['due'] for f in data['frames'] if f['row']['stem']==o['stem'])
                    delay=(r['dispatch_ns']-due)/1e6
                    virtual.append(dict(receipt=dict(submitted=True,origin=o,latest=r['latest'],
                        dispatch_ns=r['dispatch_ns'],wav=wav.name,text=text)))
                    pairs.append(dict(run=name,stem=o['stem'],track=o['track_id'],text=text,
                        original=r['text'],qwen_ms=a['prediction']['ms'],due_to_dispatch_ms=delay,
                        new_render_ms=render,duration_ms=duration,sha256=sha(wav),
                        original_duration_ms=r['duration_ms']))
                (dst/p.name).write_text(json.dumps(dict(frames=data['frames'],replies=virtual,virtual_only=True)))
            for pair,b,s in zip(pairs[start:],base[name],cutoff.simulate(dst),strict=True):
                assert b['origin']==s['origin']==pair['stem']
                pair.update(baseline=b,short=s)
                if s['stop']=='finished':
                    pair['due_to_finish_ms']=pair['due_to_dispatch_ms']+pair['duration_ms']
    assert ['trialSwap','s4','d8b01fe600a1','replacement_or_gap'] in report['suppressed']
    assert len(pairs)==12 and sum(p['baseline']['stop']=='finished' for p in pairs)==1
    for key in ['baseline','short','text']:
        print(key,Counter(p[key] if key=='text' else p[key]['stop'] for p in pairs))
    for key in ['qwen_ms','due_to_dispatch_ms','new_render_ms','duration_ms','due_to_finish_ms']:
        x=[p[key] for p in pairs if key in p]
        if x: print(key,min(x),statistics.median(x),max(x))
    print(report['suppressed'])
    (out/'comparison.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
