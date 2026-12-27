"""Offline duplicate-start veto. Run python -B digit_read/duplicate_guard.py digits.

One guard per consumer, retained across tracker resets. Call first_write under the
existing observation lock after all original gates, for the first block only.
The callback returns bytes accepted, including a partial write. Later blocks
still require the original continuous track, ID, age and interruption checks.
No persistence across process restarts. No speech or motion APIs.
"""
import hashlib
import json
import math
import re
import sys
from pathlib import Path


def valid(row):
    return (isinstance(row, dict)
            and all(isinstance(row.get(k), str) and row[k].strip()
                    for k in ('session','sequence','track_id','printed'))
            and re.fullmatch('[A-Z]{2}[0-9]{2}',row['printed'])
            and row.get('state')=='occupied' and row.get('label')=='box'
            and row.get('continuity') in ('new','continued')
            and all(type(row.get(k)) is int and row[k]>0 for k in ('source_ns','due'))
            and type(row.get('confidence')) in (int,float) and .95<=row['confidence']<=1
            and type(row.get('age_ms')) in (int,float) and 0<=row['age_ms']<=250
            and type(row.get('x_m')) in (int,float) and math.isfinite(row['x_m'])
            and row['x_m']>0)


class StartGuard:
    def __init__(self):
        self.sent=set()

    def first_write(self, origin, latest, now_ns, write):
        if not valid(origin) or not valid(latest) or type(now_ns) is not int:
            return 'unknown'
        fields=('session','sequence','printed')
        key=tuple(origin[k] for k in fields)
        if (any(origin[k]!=latest[k] for k in fields+('track_id',))
                or latest['continuity']!='continued'
                or latest['source_ns']<=origin['source_ns']
                or latest['due']<=origin['due']):
            return 'changed'
        if not round(latest['age_ms']*1e6)<=now_ns-latest['due']<=250_000_000:
            return 'expired'
        if key in self.sent:
            return 'duplicate'
        count=write()
        if type(count) is not int or count<0:
            raise IOError('invalid byte count')
        if count==0:
            return 'silent'
        self.sent.add(key)
        return 'started'


def controls(o,x,t):
    guard=StartGuard()
    def fail():
        raise AssertionError('unexpected write')
    for change in [dict(printed=None),dict(confidence=.94),dict(state='unverified'),
                   dict(track_id='other'),dict(source_ns=o['source_ns']),dict(age_ms=None)]:
        assert guard.first_write(o,dict(x,**change),t,fail)!='started'
    assert guard.first_write(o,x,x['due']+250000001,fail)=='expired'
    assert guard.first_write(o,x,t,lambda:0)=='silent'
    assert guard.first_write(o,x,t,lambda:1)=='started'
    assert guard.first_write(o,x,t,fail)=='duplicate'
    for change,result in [(dict(track_id='new'),'duplicate'),(dict(session='fresh'),'started'),
                          (dict(sequence='next'),'started'),(dict(printed='ZZ97'),'started')]:
        assert guard.first_write(dict(o,**change),dict(x,**change),t,
                                 fail if result=='duplicate' else lambda:2)==result


def replay(base):
    guard=StartGuard()
    runs={}
    tested=False
    for p in sorted(base.glob('quadD*/receipt.json')):
        raw=p.read_bytes()
        d=json.loads(raw)
        assert d['exit']==0 and len(d['frames'])==35 and d['motion_requests']==0
        rows={e['row']['stem']:e['row'] for e in d['frames']}
        seen=set()
        attempts=[]
        silent=set()
        for r in d['replies']:
            o=rows[r['origin']]
            code=o['printed']
            event=dict(code=code,track=o['track_id'],status=r['status'],blocks=len(r['chunks']))
            attempts.append(event)
            if not r['chunks']:
                silent.add(code)
                event['decision']='silent'
                continue
            t,stem,age,size=r['chunks'][0]
            x=rows[stem]
            assert size>0 and age==t-x['due'] and r['printed']==code
            if not tested:
                controls(o,x,t)
                tested=True
            result=guard.first_write(o,x,t,lambda:size)
            assert result==('duplicate' if code in seen else 'started'),(p,result)
            event.update(decision=result,after_silence=code in silent)
            seen.add(code)
        runs[p.parent.name]=dict(sha256=hashlib.sha256(raw).hexdigest(),attempts=attempts)
    assert len(runs)==12 and tested
    events=[e for run in runs.values() for e in run['attempts']]
    dup=[e for e in events if e['decision']=='duplicate']
    assert len(dup)==1 and dup[0]['code']=='VL41' and dup[0] in runs['quadD114']['attempts']
    return dict(runs=runs,starts=sum(e['decision']=='started' for e in events),
                suppressed=len(dup),suppressed_blocks=sum(e['blocks'] for e in dup),
                silent=sum(e['decision']=='silent' for e in events),
                starts_after_silence=sum(e.get('after_silence',False) and e['decision']=='started' for e in events))


if __name__=='__main__':
    if not __debug__:raise RuntimeError('enable assertions')
    print(json.dumps(replay(Path(sys.argv[1])),indent=2))
