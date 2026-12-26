"""Replay prior development pixels and test missing evidence using the same crops."""
from pathlib import Path
import json
import sys
import re
from collections import Counter
from compare_recovery import module
from unseen_review import load,sha
import cv2

def accepted(reader,im,roi):
    text,confidence=reader.read(im,roi)
    return text if confidence>=.95 and re.fullmatch("[A-Z]{2}[0-9]{2}",text) else None

def run(old,new):
    readers=[module(p/"read_id.py") for p in (old,new)]
    result=Counter()
    names=("quadR14","quadR24","quadR34","quadR44") if old.name=="repeats" else ("quadP14","quadP24","quadP34")
    for name in names:
        folder=old/name
        truth=load(folder/"truth.json")
        for entry in load(folder/"receipt.json")["frames"]:
            row=entry["row"]
            if row["label"]!="box": continue
            roi=row["evidence"]["roi"]
            path=folder/"scenes"/(row["stem"]+".png")
            assert sha(path)==entry["frame"]["sha256"][path.name]
            im=cv2.imread(str(path))
            expected=truth[path.name]["target"]["id"]
            a,b=[accepted(reader,im,roi) for reader in readers]
            assert a==row.get("printed")
            result["crops"]+=1
            result["prior_correct"]+=int(a==expected)
            result["candidate_correct"]+=int(b==expected)
            result["candidate_wrong"]+=int(b is not None and b!=expected)
            result["regressions"]+=int(a==expected and b!=expected)
            if old.name=="repeats":
                result[expected+"_correct"]+=int(b==expected)
            if expected=="AA00":
                result["aa00"]+=1
                result["aa00_recovered"]+=int(b==expected)
            x,y,X,Y=roi
            for kind,left,right in (("blank",x,X),("hidden_digits",(x+X)//2,X),("hidden_letters",x,(x+X)//2)):
                masked=im.copy()
                masked[y:Y,left:right]=128
                result[kind+"_accepted"]+=int(accepted(readers[1],masked,roi) is not None)
    return result

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    print(json.dumps(run(*[Path(x).resolve() for x in sys.argv[1:]]),indent=2))
