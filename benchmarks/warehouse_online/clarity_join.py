"""Apply blind decodes only to byte-identical, identically trimmed completed WAVs."""
from pathlib import Path
from hashlib import sha256
import json
import sys
from unseen_review import load

ROOTS=("literal","clarity","quiet_clarity","quiet_literal","fast_clarity")
def join(base):
    bench=base/"clarity"
    tr=load(bench/"comparison-transcript.json")
    rendered=load(bench/"comparison"/"receipt.json")["replies"]
    files={(x["sha"],tuple(x["trim"])):x for x in rendered}
    assert len(files)==12
    captures={}
    for name in ROOTS:
        root=base/name
        clips={}
        images={}
        for path in sorted(root.glob("quadP*/receipt.json")):
            d=load(path)
            for x in d["replies"]:
                if x["status"]!="finished":
                    continue
                h=x["sha"]
                assert sha256((path.parent/(x["origin"]+".wav")).read_bytes()).hexdigest()==h
                r=files[h,tuple(x["trim"])]
                assert r["text"]==x["text"] and r["mode"]==int(name.endswith("clarity"))
                clips[h]=tr[h]
            if path.parent.name in ("quadP14","quadP24","quadP34"):
                for element in d["frames"]:
                    f=element["frame"]
                    images[path.parent.name,f["index"]]=f["sha256"][f["stem"]+".png"]
        assert len(images)==105
        captures[name]=images
        (root/"final-decode.json").write_text(json.dumps(clips,indent=2))
    return {n:sum(captures[n][k]==v for k,v in captures["literal"].items()) for n in ROOTS}

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    print(json.dumps(join(Path(sys.argv[1])),indent=2))
