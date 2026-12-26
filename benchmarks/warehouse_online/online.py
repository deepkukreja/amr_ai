"""Run from the experiment directory. Input is a fixed Gazebo capture, never truth or stored tracks."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
from itertools import groupby
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns as clock, sleep

here=Path(__file__).resolve().parent
for d in ("vision-refresh","warehouse_refresh"):
    sys.path.insert(0,str(here.parent/d))
from joined import Voice, Warm, Advance, compare, MODEL, check_model
from latency import query

TEXT={"box":"Box.","crate":"Crate.","unknown obstruction":"Obstruction."}


def ms(start):
    return (clock()-start)/1e6


def classify(root, frame, row):
    image=(root/"scenes"/(row["stem"]+".png")).read_bytes()
    assert hashlib.sha256(image).hexdigest()==frame["sha256"][row["stem"]+".png"]
    return query(image,dict(row["evidence"],candidate=row["label"]),"hint")


def answer(root, frame, row, voice, due, hold_until=0):
    pred=classify(root,frame,row)
    result=dict(stem=row["stem"],prediction=pred,answer_ms=ms(due))
    if pred["label"]!=row["label"]:
        return dict(result,reason="disagreement")
    if hold_until:
        sleep(max(0,(hold_until-clock())/1e9))
        result["released_ns"]=clock()
    receipt=voice.dispatch(row,TEXT[row["label"]])
    if receipt["submitted"]:
        result["total_ms"]=(receipt["dispatch_ns"]-due)/1e6
        result["duplicate"]=voice.dispatch(row,TEXT[row["label"]])["reason"]
    return dict(result,reason=receipt["reason"],receipt=receipt)


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("root",type=Path)
    cli.add_argument("detector")
    cli.add_argument("out",type=Path)
    cli.add_argument("--delay-swap",action="store_true")
    args=cli.parse_args()
    root=args.root
    args.out.mkdir()
    data=(root/"manifest.json").read_bytes()
    manifest=json.loads(data)
    cmd=["wsl.exe","--exec",os.environ["WSL_PYTHON"],"-B","observe.py",args.detector,root.as_posix()]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
        try:
            assert child.stdout.readline().strip()==hashlib.sha256(data).hexdigest()
            with Warm() as worker, ThreadPoolExecutor(1) as pool:
                # Prime with blank pixels, without any measured scene or stored answer.
                import numpy as np
                import cv2
                blank=cv2.imencode(".png",np.zeros((224,224,3),dtype=np.uint8))[1].tobytes()
                query(blank,dict(u=[30,194],v=112,candidate="unknown obstruction"),"hint")
                check_model()
                for seq,group in groupby(manifest["frames"],lambda f:f["sequence"]):
                    progress=Advance(worker)
                    voice=Voice(args.out/seq,renderer=progress,pace=True)
                    jobs=[]
                    attempted=set()
                    records=[]
                    start=clock()
                    for i,f in enumerate(group):
                        if not i:
                            first=f["rgb_ns"]
                        due=start+f["rgb_ns"]-first
                        sleep(max(0,(due-clock())/1e9))
                        child.stdin.write(f["stem"]+"\n")
                        child.stdin.flush()
                        row=json.loads(child.stdout.readline())
                        assert row["stem"]==f["stem"] and row["source_ns"]==f["rgb_ns"]
                        row["age_ms"]=ms(due)
                        valid=voice.observe(row)
                        progress.arrived.set()
                        records.append(dict(row=row,due=due))
                        key=row["track_id"]
                        if (valid and key and row["continuity"]=="continued" and key not in attempted
                                and (not jobs or jobs[-1].done())):
                            attempted.add(key)
                            hold=start+1800000000 if args.delay_swap and seq=="s4" and not jobs else 0
                            jobs.append(pool.submit(answer,root,f,row,voice,due,hold))
                    results=[j.result() for j in jobs]
                    out=dict(sequence=seq,frames=records,replies=results)
                    (args.out/(seq+".json")).write_text(json.dumps(out,indent=2))
                    print(seq,len(records),max(round(r["row"]["age_ms"]) for r in records),
                          [(r["reason"],round(r.get("total_ms",r["answer_ms"]))) for r in results],flush=True)
        finally:
            child.stdin.close()
            compare.call("generate",model=MODEL,keep_alive=0)


if __name__=="__main__":
    main()
