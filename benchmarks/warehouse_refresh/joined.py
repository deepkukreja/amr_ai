"""Wall-paced replay of saved 10 Hz tracks. Speech goes only to the null sink."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from time import monotonic_ns, sleep

sys.path.insert(0,str(Path(__file__).resolve().parent/"voice"))
from voice import Voice
from sample import predict, check_model, compare, MODEL
from warm import Warm, Advance

TEXT = {"box":"I see a box in the aisle.", "crate":"I see a crate in the aisle.",
        "unknown obstruction":"I see an obstruction in the aisle."}


def run(name, frames, index, dest, worker=None):
    progress = Advance(worker) if worker else None
    v = Voice(dest/name,renderer=progress) if worker else Voice(dest/name)
    arrivals = []
    origin = frames[index]
    def answer():
        query = predict(origin, "hint")
        end = monotonic_ns()
        if name == "swap":
            sleep(1.5)  # deliberately delay this response through the replacement
        if name == "cleared":
            sleep(.75)
        if query["label"] != origin["label"]:
            return dict(result="disagreement", query=query, end=end)
        r = v.dispatch(origin,TEXT[origin["label"]])
        result = dict(result=r["reason"],query=query,end=end,receipt=r)
        if r["submitted"]:
            result["duplicate"] = v.dispatch(origin,TEXT[origin["label"]])["reason"]
        return result

    with ThreadPoolExecutor(max_workers=1) as pool:
        start = monotonic_ns()
        for i,frame in enumerate(frames):
            target = start + frame["source_ns"] - frames[0]["source_ns"]
            sleep(max(0,(target-monotonic_ns())/1e9))
            now = monotonic_ns()
            f = dict(frame, age_ms=max(0,(now-target)/1e6))
            v.observe(f)
            if progress:
                progress.arrived.set()
            arrivals.append(dict(stem=f["stem"], at=now, target=target))
            if i==index:
                origin=f
                future=pool.submit(answer)
            if i>=index and future.done() and name!="swap":
                break
        result=future.result()
    result.update(origin=origin, arrivals=arrivals, index=index, name=name)
    (dest/(name+".json")).write_text(json.dumps(result,indent=2))
    print(name, result["result"],round(result["query"]["ms"]),result.get("receipt",{}).get("age_ms"),flush=True)


if __name__=="__main__":
    path=Path(sys.argv[1])
    path.mkdir()
    all_frames=json.loads(Path("independent.json").read_text())["frames"]
    seq=lambda n:[r for r in all_frames if r["sequence"]=="s"+str(n)]
    try:
        predict(seq(3)[26],"hint")
        check_model()
        for case, n, i in [("crate",3,2),("clear",1,18),("swap",4,3),("uncertain",2,3),("late",3,21)]:
            run(case,seq(n),i,path)
        with Warm() as worker:
            for case, n, i in [("warm",3,2),("repeat",3,7),("cleared",1,16),("relabeled",3,25),
                               ("changed",4,3),("second",4,18),("frozen",3,6),("newcrate",4,21),
                               ("generic",1,11)]:
                stream=seq(n)
                if case=="frozen":
                    stream=stream[:i+1]
                run(case,stream,i,path,worker)
    finally:
        compare.call("generate",model=MODEL,keep_alive=0)
