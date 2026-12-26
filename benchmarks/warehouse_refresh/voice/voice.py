"""File-only simulation bench. Pass approved class-only speech, never raw model text."""
import hashlib, json, math, os, subprocess, sys, threading, time, uuid, wave
from pathlib import Path

TTL = 250_000_000
def render(path, text):
    script = Path(__file__).with_name("render.ps1").read_text(encoding="ascii")
    subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
                   env=dict(os.environ,RBW_WAV=str(path),RBW_LINE=text),
                   check=True,timeout=30,stdin=subprocess.DEVNULL)

def key(f):
    return (f.get("session"),f.get("sequence"),f.get("track_id"))

def valid(f):
    return (all(isinstance(x,str) and x.strip() for x in (*key(f), f.get("stem")))
            and f.get("continuity","continued") in ("continued","new") and f.get("state")=="occupied" and f.get("label") in ("box","crate","unknown obstruction")
            and type(f.get("source_ns")) is int and f["source_ns"]>0
            and type(f.get("x_m")) in (int,float) and math.isfinite(f["x_m"]) and f["x_m"]>0
            and type(f.get("age_ms",0)) in (int,float) and 0<=f.get("age_ms",0)<=250)

class Voice:
    def __init__(self,output_dir,*,renderer=render,clock=time.monotonic_ns,pace=False,sleep=time.sleep):
        self.pace,self.sleep=pace,sleep
        self.playing=False
        self.root=Path(output_dir).resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.clock,self.renderer=clock,renderer
        self.lock=threading.Lock()
        self.last=None
        self.origins={}
        self.used=set()
        self.pending=set()
        self.high={}
        self.reason="missing"

    def observe(self,frame):
        f=dict(frame or {})
        with self.lock:
            now=self.clock()
            k=key(f)
            stamp=f.get("source_ns")
            bad=None
            if not valid(f):
                bad="missing_clear_or_invalid"
            elif stamp<=self.high.get(k[:2],0):
                bad="frozen_or_reordered"
            if all(isinstance(x,str) for x in k[:2]) and type(stamp) is int:
                self.high[k[:2]]=max(stamp,self.high.get(k[:2],0))
            if bad:
                self.last=None
                self.origins.clear()
                self.reason=bad
                return False
            if self.last:
                old=self.last
                if (f.get("continuity")=="new" or key(old)!=k or old["label"]!=f["label"] or
                    stamp-old["source_ns"]>TTL or now-self.received+old.get("age_ms",0)*1e6>TTL):
                    self.origins.clear()
                    self.reason="replacement_or_gap"
            self.last=f
            self.received=now
            self.origins[stamp]=f
            return True

    def dispatch(self,origin,text):
        origin=dict(origin or {})
        k=key(origin)
        token=uuid.uuid4().hex
        path=self.root/(token+".wav")
        start=self.clock()
        r=dict(origin=origin,text=text,submitted=False,motion_requests=0,sink="suppressed",
               start_ns=start,voice="Microsoft Zira Desktop",attempt=token)
        def check():
            if valid(origin) and k in self.used:
                return "duplicate"
            if not valid(origin) or self.origins.get(origin.get("source_ns"))!=origin:
                return self.reason
            if not self.last or key(self.last)!=k or self.last["label"]!=origin["label"]:
                return "changed"
            if self.last["source_ns"]<=origin["source_ns"]:
                return "no_advance"
            return None
        def finish(reason):
            r["reason"]=reason
            r["elapsed_ms"]=(self.clock()-start)/1e6
            with (self.root/(token+".json")).open("x",encoding="utf8") as out:
                json.dump(r,out,indent=2)
            return r
        with self.lock:
            problem=check()
            if problem and problem!="no_advance":
                return finish(problem)
            if k in self.pending:
                return finish("pending")
            self.pending.add(k)
            before=self.last["source_ns"]
        try:
            self.renderer(path,text)
            with wave.open(str(path),"rb") as w:
                rate=w.getframerate()
                width=w.getsampwidth()*w.getnchannels()
                pcm=w.readframes(w.getnframes())
                assert pcm and w.getcomptype()=="NONE"
                r.update(duration_ms=w.getnframes()*1000/w.getframerate())
            r.update(wav=path.name,wav_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                     pcm_sha256=hashlib.sha256(pcm).hexdigest(),render_ms=(self.clock()-start)/1e6)
            if self.pace:
                reason=self._stream(r,pcm,rate,width,check,before)
                return finish(reason)
            with open(os.devnull,"wb",buffering=0) as sink,self.lock:
                problem=check()
                r["latest"]=self.last
                if problem:
                    return finish(problem)
                if self.last["source_ns"]<=before:
                    return finish("no_advance_during_render")
                r["receipt_ns"]=self.received
                now=self.clock()
                age=now-self.received+self.last.get("age_ms",0)*1e6
                r["age_ms"]=age/1e6
                if not 0<=age<=TTL:
                    return finish("expired")
                sent=0
                while sent<len(pcm):
                    count=sink.write(pcm[sent:sent+4096])
                    if not count:
                        raise IOError('incomplete null write')
                    sent+=count
                self.used.add(k)
                r.update(submitted=True,sink="os.devnull",dispatch_ns=now,bytes=len(pcm))
                return finish("accepted")
        finally:
            with self.lock:
                self.pending.discard(k)

    def _stream(self,r,pcm,rate,width,check,before):
        """Only commit the next 20 ms. Never queue the remainder or catch up in bursts."""
        origin=r["origin"]
        size=max(1,rate//50)*width
        sent=0
        r.update(chunks=[],full_bytes=len(pcm))
        try:
            with open(os.devnull,"wb",buffering=0) as sink:
                while sent<len(pcm):
                    with self.lock:
                        now=self.clock()
                        if not sent:
                            problem=check()
                            r["latest"]=self.last
                            if problem:
                                return problem
                            if self.playing:
                                return "busy"
                            if self.last["source_ns"]<=before:
                                return "no_advance_during_render"
                        elif self.origins.get(origin["source_ns"])!=origin:
                            r.update(stop_ns=now,stop_frame=self.last)
                            return "track_lost"
                        age=now-self.received+self.last.get("age_ms",0)*1e6
                        if not 0<=age<=TTL:
                            r.update(stop_ns=now,stop_frame=self.last)
                            return "expired"
                        block=pcm[sent:sent+size]
                        if sink.write(block)!=len(block):
                            raise IOError("incomplete PCM block")
                        if not sent:
                            self.playing=True
                            self.used.add(key(origin))
                            r.update(submitted=True,sink="os.devnull",dispatch_ns=now,
                                     receipt_ns=self.received,age_ms=age/1e6)
                        sent+=len(block)
                        r["chunks"].append(dict(at_ns=now,stem=self.last["stem"],
                                                age_ms=age/1e6,end_byte=sent))
                    self.sleep(len(block)/(width*rate))
            return "accepted"
        finally:
            if sent:
                with self.lock:
                    self.playing=False
                r.update(bytes=sent,sent_sha256=hashlib.sha256(pcm[:sent]).hexdigest(),
                         completed=sent==len(pcm))

if __name__=="__main__":
    from concurrent.futures import ThreadPoolExecutor
    schedule=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    v=Voice(sys.argv[2])
    events=schedule["frames"]+[dict(at_ms=schedule["dispatch_ms"])]
    with ThreadPoolExecutor(1) as worker:
        t=time.monotonic()
        for e in sorted(events,key=lambda x:x["at_ms"]):
            time.sleep(max(0,t+e["at_ms"]/1000-time.monotonic()))
            if "frame" in e:
                v.observe(e["frame"])
            else:
                job=worker.submit(v.dispatch,schedule["origin"],schedule["text"])
    print(json.dumps(job.result()))
