"""Windows host, WSL Gazebo. No audio device or robot command interface."""
import sys,os,json,subprocess,wave,time,hashlib,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online import Voice,Warm,query,check_model,classify,compare,MODEL
from cutoff import allowed
now=time.perf_counter_ns
words={'box':'Box.','crate':'Crate.','unknown obstruction':'Obstruction.'}

def speak(root,f,o,due,v,worker,hold,image):
    import base64
    raw=base64.b64decode(image)
    assert hashlib.sha256(raw).hexdigest()==f['sha256'][o['stem']+'.png']
    path=root/(o['stem']+'.wav')
    start=now()
    def render():
        worker.render(path,words[o['label']])
        return (now()-start)/1e6
    with ThreadPoolExecutor(1) as renderer:
        task=renderer.submit(render)
        pred=query(raw,dict(o['evidence'],candidate=o['label']),'hint')
        answer=(now()-due)/1e6
        render_ms=task.result()
    r=dict(origin=o['stem'],prediction=pred,answer_ms=answer,chunks=[])
    if pred['label']!=o['label']:
        return dict(r,status='disagreement')
    if hold:
        deadline=now()+3_000_000_000
        while now()<deadline:
            with v.lock:
                if v.last and v.last['track_id']!=o['track_id'] and v.last['label']==o['label']:
                    r['replacement_seen']=v.last['stem']
                    break
            time.sleep(.005)
    with wave.open(str(path)) as w:
        assert w.getsampwidth()==2 and w.getnchannels()==1
        rate=w.getframerate()
        pcm=np.frombuffer(w.readframes(w.getnframes()),'<i2')
    active=np.flatnonzero(pcm)
    a=max(0,active[0]-rate//50)
    b=min(len(pcm),active[-1]+1+rate//50)
    r.update(text=words[o['label']],sha=hashlib.sha256(path.read_bytes()).hexdigest(),
             render_ms=render_ms,raw_ms=len(pcm)*1000/rate,trim=[int(a),int(b)],rate=rate)
    pcm=pcm[a:b]
    first=None
    with open(os.devnull,'wb',buffering=0) as sink:
        for i in range(0,len(pcm),rate//50):
            chunk=pcm[i:i+rate//50].tobytes()
            with v.lock:
                row=v.last
                t=now()
                if not row or v.origins.get(o['source_ns'])!=o or row['source_ns']<=o['source_ns']:
                    return dict(r,status='lost')
                age=t-row['due']
                if not allowed(o,row,age):
                    return dict(r,status='expired')
                if first is None:
                    first=t
                    r['onset_ms']=(t-due)/1e6
                assert sink.write(chunk)==len(chunk)
                r['chunks'].append([t,row['stem'],age,len(chunk)])
            time.sleep(max(0,(first-now())/1e9+min(i+rate//50,len(pcm))/rate))
    return dict(r,status='finished',finish_ms=(now()-due)/1e6,end=now())

def run(root,bay,hold,worker):
    assert re.fullmatch('[A-Za-z0-9_-]+',root.name) and bay in range(1,5)
    (root/'sim').mkdir(parents=True)
    cmd=f'source /opt/ros/jazzy/setup.bash && export PYTHONPATH="$PWD/det/fast:$PYTHONPATH" && cd live/{root.name}/sim && exec python3 -B ../../producer.py {bay}'
    v=Voice(root/'audio',clock=now)
    frames=[]
    jobs=[]
    seen=set()
    with subprocess.Popen(['wsl.exe','-e','bash','-lc',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child,ThreadPoolExecutor(1) as pool:
        samples=[]
        for _ in range(12):
            t=now()
            print('ping',file=child.stdin,flush=True)
            stamp=int(child.stdout.readline())
            samples.append((now()-t,t-stamp))
        err,offset=min(samples)
        assert err<10_000_000
        print('go',file=child.stdin,flush=True)
        import threading
        def beat():
            try:
                while len(frames)<35 and child.poll() is None:
                    os.write(child.stdin.fileno(),(str(now())+'\n').encode())
                    time.sleep(.005)
            except (BrokenPipeError,OSError,ValueError):
                pass
        thread=threading.Thread(target=beat,daemon=True)
        thread.start()
        for line in child.stdout:
            f,row,image=json.loads(line)
            due=f['bound']
            assert 0<due<=now()
            row.update(due=due,age_ms=(now()-due)/1e6)
            frames.append(dict(frame=f,row=row))
            valid=v.observe(row)
            key=row['track_id']
            if valid and row['continuity']=='continued' and key not in seen:
                seen.add(key)
                jobs.append(pool.submit(speak,root,f,row,due,v,worker,hold and len(jobs)==0,image))
        results=[j.result() for j in jobs]
        code=child.wait()
        (root/'receipt.json').write_text(json.dumps(dict(frames=frames,replies=results,offset=offset,error_ns=err,exit=code,motion_requests=0),indent=2))
        print(root,len(frames),[(r['status'],r.get('onset_ms'),r.get('finish_ms'),r.get('raw_ms')) for r in results],flush=True)
        assert code==0 and len(frames)==35

if __name__=='__main__':
    if not __debug__: raise RuntimeError('assertions required')
    with Warm() as worker:
        try:
            query(cv2.imencode('.png',np.zeros((224,224,3),np.uint8))[1].tobytes(),dict(u=[30,194],v=112,candidate='unknown obstruction'),'hint')
            from latency import PIN
            print(MODEL,PIN,check_model(),flush=True)
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                worker.render(Path(tmp)/'warm.wav','Ready.')
            for arg in sys.argv[1:]:
                run(Path('live')/arg,int(arg[-1]),'hold' in arg,worker)
        finally:
            compare.call('generate',model=MODEL,keep_alive=0)
