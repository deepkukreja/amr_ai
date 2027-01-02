"""Windows host, WSL Gazebo. No audio device or robot command interface."""
import sys,os,json,subprocess,wave,time,hashlib,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import base64
from read_id import read
from retry import Attempts
from duplicate_guard import StartGuard
from speech import phrase
import cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online import Voice,Warm,query,check_model,classify,compare,MODEL
from cutoff import allowed
now=time.perf_counter_ns

class QuadVoice(Warm):
    """Render locally without opening an audio device."""
    def __enter__(self):
        code=Path(__file__).with_name("quad_voice.ps1").read_text(encoding="ascii")
        self.process=subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",code],
                                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        if self.process.stdout.readline().strip()!="ready":
            raise RuntimeError("Voice startup")
        return self

def speak(root,f,o,due,v,worker,hold,raw):
    f['speech_worker_ns']=now()
    path=root/(o['stem']+'.wav')
    label=o.get("printed")
    text=phrase(label)
    start=now()
    def render():
        worker.render(path,text)
        return (now()-start)/1e6
    with ThreadPoolExecutor(1) as renderer:
        task=renderer.submit(render)
        f["query_start_ns"]=now()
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
    r.update(text=text,printed=label,sha=hashlib.sha256(path.read_bytes()).hexdigest(),
             render_ms=render_ms,raw_ms=len(pcm)*1000/rate,trim=[int(a),int(b)],rate=rate)
    pcm=pcm[a:b]
    first=None
    with open(os.devnull,'wb',buffering=0) as sink:
        for i in range(0,len(pcm),rate//50):
            chunk=pcm[i:i+rate//50].tobytes()
            with v.lock:
                row=v.last
                t=now()
                if label and (not row or row.get("printed")!=label):
                    return dict(r,status="id_changed_or_unreadable",last_id=row.get("printed") if row else None)
                if not row or v.origins.get(o['source_ns'])!=o or row['source_ns']<=o['source_ns']:
                    return dict(r,status='lost')
                if label and (row['continuity']!='continued' or len(v.origins)<2):
                    return dict(r,status='unconfirmed')
                age=t-row['due']
                if not allowed(o,row,age):
                    return dict(r,status='expired')
                if first is None:
                    def submit():
                        n=sink.write(chunk)
                        if n!=len(chunk):
                            raise IOError("short write")
                        return n
                    decision=v.start_guard.first_write(o,row,t,submit)
                    r["first_write"]=[decision,t,row["stem"]]
                    if decision!="started":
                        return dict(r,status="guard_"+decision)
                    first=t
                    r['onset_ms']=(t-due)/1e6
                elif sink.write(chunk)!=len(chunk): raise IOError('short write')
                r['chunks'].append([t,row['stem'],age,len(chunk)])
            time.sleep(max(0,(first-now())/1e9+min(i+rate//50,len(pcm))/rate))
    with v.lock:
        end=now()
        row=v.last
        if (label and (not row or row.get('printed')!=label)) or not row or v.origins.get(o['source_ns'])!=o or not allowed(o,row,end-row['due']):
            return dict(r,status='unconfirmed_end')
        return dict(r,status='finished',finish_ms=(end-due)/1e6,end=end,final_stem=row['stem'])

def run(root,bay,hold,worker):
    assert re.fullmatch('[A-Za-z0-9_-]+',root.name) and bay in range(1,5)
    (root/'sim').mkdir(parents=True)
    cmd=f'source /opt/ros/jazzy/setup.bash && export PYTHONPATH="$PWD/det/fast:$PYTHONPATH" && cd {root.as_posix()}/sim && exec python3 -B ../../producer.py {bay}'
    if root.name.startswith("quad"):
        cmd+=" --quad"
    v=Voice(root/'audio',clock=now)
    v.start_guard=StartGuard()
    frames=[]
    jobs=[]
    attempts=Attempts()
    injected=False
    with subprocess.Popen(['wsl.exe','-e','bash','-lc',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child,ThreadPoolExecutor(1) as pool:
        # Complete the identical synthetic request before admitting sensor traffic.
        # No live frame waits behind warm-up, and the heartbeat starts as before.
        warm_start=now()
        pixels=np.random.default_rng(7).integers(0,256,(224,224,3),dtype=np.uint8)
        warm=pool.submit(query,cv2.imencode('.png',pixels)[1].tobytes(),
                         dict(u=[30,194],v=112,candidate='unknown obstruction'),'hint')
        warm.result()
        warm_end=now()
        marker_ns=None
        samples=[]
        for _ in range(12):
            t=now()
            print('ping',file=child.stdin,flush=True)
            stamp=int(child.stdout.readline())
            samples.append((now()-t,t-stamp))
        err,offset=min(samples)
        assert err<10_000_000
        go_ns=now()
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
            received=now()
            if line.strip()=='warm':
                marker_ns=received
                # Keep the GPU warm during simulator startup. No sensor or ID is
                # available to this task. Its answer is never consumed by speech.
                def prime():
                    noise=np.random.default_rng(89).integers(0,256,(224,224,3),dtype=np.uint8)
                    result=query(cv2.imencode('.png',noise)[1].tobytes(),
                                 dict(u=[30,194],v=112,candidate='unknown obstruction'),'hint')
                    return dict(finished_ns=now(),query=result)
                priming=pool.submit(prime)
                continue
            f,row,image=json.loads(line)
            due=f['bound']
            assert 0<due<=received
            f['host_received_ns']=received
            if row["label"]=="box":
                start=now()
                raw=base64.b64decode(image)
                assert hashlib.sha256(raw).hexdigest()==f["sha256"][row["stem"]+".png"]
                im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
                f['ocr_start_ns']=now()
                code,confidence=read(im,row["evidence"]["roi"])
                f['ocr_end_ns']=now()
                row.update(ocr_ms=(now()-start)/1e6,confidence=confidence,
                           printed=code if re.fullmatch("[A-Z]{2}[0-9]{2}",code) and confidence>=.95 else None)
                if ("drop" in root.name and not injected and f["index"]>=17
                        and row["printed"] and v.last and v.last.get("track_id")==row["track_id"]
                        and v.last.get("printed")==row["printed"]):
                    row.update(injected_unreadable=True,printed=None)
                    injected=True
            row.update(due=due,age_ms=(now()-due)/1e6)
            frames.append(dict(frame=f,row=row))
            if not row.get('printed'):
                v.observe(None)
                continue
            if v.last and v.last.get('printed')!=row.get('printed'):
                v.observe(None)
            valid=v.observe(row)
            if valid and attempts.eligible(row):
                f["speech_submit_ns"]=now()
                jobs.append(pool.submit(speak,root,f,row,due,v,worker,hold and len(jobs)==0,raw))
                attempts.remember(row,jobs[-1])
        results=[j.result() for j in jobs]
        if frames:
            frames[0]['frame']['startup_ns']=dict(warm_start=warm_start,warm_end=warm_end,
                                                   go=go_ns,marker=marker_ns,prime=priming.result())
        code=child.wait()
        (root/'receipt.json').write_text(json.dumps(dict(warm=warm.result(),frames=frames,replies=results,offset=offset,error_ns=err,exit=code,motion_requests=0),indent=2))
        print(root,len(frames),[(r['status'],r.get('onset_ms'),r.get('finish_ms'),r.get('raw_ms')) for r in results],flush=True)
        assert code==0 and len(frames)==35

if __name__=='__main__':
    if not __debug__: raise RuntimeError('assertions required')
    # Initialize the CPU recognizer before any live data arrives.
    read(np.zeros((270,480,3),np.uint8),[50,50,180,190])
    quad=[a.startswith('quad') for a in sys.argv[1:]]
    assert quad and len(set(quad))==1
    with (QuadVoice() if quad[0] else Warm()) as worker:
        try:
            query(cv2.imencode('.png',np.zeros((224,224,3),np.uint8))[1].tobytes(),dict(u=[30,194],v=112,candidate='unknown obstruction'),'hint')
            from latency import PIN
            print(MODEL,PIN,check_model(),flush=True)
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                worker.render(Path(tmp)/'warm.wav','Ready.')
            for arg in sys.argv[1:]:
                run(Path(__file__).resolve().parent.relative_to(Path.cwd())/arg,int(arg[-1]),'hold' in arg,worker)
        finally:
            compare.call('generate',model=MODEL,keep_alive=0)
