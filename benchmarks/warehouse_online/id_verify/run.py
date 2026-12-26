"""Windows host, WSL Gazebo. No audio device or robot command interface."""
import sys,os,json,subprocess,wave,time,hashlib,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import base64
from read_id import read
import cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from online import Voice,Warm,query,check_model,classify,compare,MODEL
from cutoff import allowed
now=time.perf_counter_ns
words={'box':'Box.','crate':'Crate.','unknown obstruction':'Obstruction.'}

class QuadVoice(Warm):
    """Use Zira at a faster rate in an isolated file-only worker."""
    def __enter__(self):
        code=Path(__file__).with_name("quad_voice.ps1").read_text(encoding="ascii")
        self.process=subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",code],
                                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        if self.process.stdout.readline().strip()!="ready":
            raise RuntimeError("Zira startup")
        return self

def speak(root,f,o,due,v,worker,hold,image):
    import base64
    raw=base64.b64decode(image)
    assert hashlib.sha256(raw).hexdigest()==f['sha256'][o['stem']+'.png']
    path=root/(o['stem']+'.wav')
    label=o.get("printed")
    text=(" ".join(label[:2])+" "+(" ".join(label[2:]) if label[2]=="0" else label[2:])+".") if label else words[o["label"]]
    start=now()
    def render():
        worker.render(path,text)
        return (now()-start)/1e6
    with ThreadPoolExecutor(1) as renderer:
        task=renderer.submit(render)
        pred=query(raw,dict(o['evidence'],candidate=o['label']),'hint')
        answer=(now()-due)/1e6
        render_ms=task.result()
    r=dict(origin=o['stem'],prediction=pred,answer_ms=answer,chunks=[])
    if pred['label']!=o['label']:
        with v.lock:
            support=list(v.origins.values())
            if (not root.name.startswith('quad') or o['label']!='unknown obstruction'
                    or v.origins.get(o['source_ns'])!=o or len(support)<4
                    or any(x['track_id']!=o['track_id'] or x['label']!=o['label']
                           or x['evidence'].get('surfaces')!=1 or x['evidence'].get('support',0)<3
                           for x in support[-4:])):
                return dict(r,status='disagreement')
            r['generic_support']=[x['stem'] for x in support[-4:]]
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
                    first=t
                    r['onset_ms']=(t-due)/1e6
                if sink.write(chunk)!=len(chunk): raise IOError('short write')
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
            if line.strip()=='warm':
                # Warm the image encoder after simulator startup, without sensor pixels.
                pixels=np.random.default_rng(7).integers(0,256,(224,224,3),dtype=np.uint8)
                warm=pool.submit(query,cv2.imencode('.png',pixels)[1].tobytes(),
                                 dict(u=[30,194],v=112,candidate='unknown obstruction'),'hint')
                continue
            f,row,image=json.loads(line)
            due=f['bound']
            assert 0<due<=now()
            guarded="base" not in root.name
            if guarded and row["label"]=="box":
                start=now()
                raw=base64.b64decode(image)
                assert hashlib.sha256(raw).hexdigest()==f["sha256"][row["stem"]+".png"]
                im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
                code,confidence=read(im,row["evidence"]["roi"])
                row.update(ocr_ms=(now()-start)/1e6,confidence=confidence,
                           printed=code if re.fullmatch("[A-Z]{2}[0-9]{2}",code) and confidence>=.95 else None)
            row.update(due=due,age_ms=(now()-due)/1e6)
            frames.append(dict(frame=f,row=row))
            if guarded and row['label']=='box' and not row.get('printed'):
                v.observe(None)
                continue
            if guarded and v.last and v.last.get('printed')!=row.get('printed'):
                v.observe(None)
            valid=v.observe(row)
            key=row['track_id']
            if guarded and (row['label']!='box' or not row.get('printed')):continue
            if valid and (guarded or row['continuity']=='continued') and key not in seen:
                seen.add(key)
                jobs.append(pool.submit(speak,root,f,row,due,v,worker,hold and len(jobs)==0,image))
        results=[j.result() for j in jobs]
        code=child.wait()
        (root/'receipt.json').write_text(json.dumps(dict(warm=warm.result(),frames=frames,replies=results,offset=offset,error_ns=err,exit=code,motion_requests=0),indent=2))
        print(root,len(frames),[(r['status'],r.get('onset_ms'),r.get('finish_ms'),r.get('raw_ms')) for r in results],flush=True)
        assert code==0 and len(frames)==35

if __name__=='__main__':
    if not __debug__: raise RuntimeError('assertions required')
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
