"""Synthetic format challenges only. No tracking, speech or simulation credit."""
import json
import sys
from collections import Counter
from pathlib import Path

from glyph_review import module
from unseen_review import load, sha


def historical(root):
    """Use only the recorded box crops, isolating the OCR change from tracking."""
    reader=module(root)
    previous=module(root.parent/"steady_blind") if root.name=="clear_blind" else None
    failures=[]
    result={}
    for series in ("angles","zeros","digits","glyph_blind","onset"):
        counts=Counter()
        lost=Counter()
        for file in sorted((root.parent/series).glob("quad*/receipt.json")):
            if not file.parent.name[-2].isdigit():
                continue
            truth=load(file.parent/"truth.json")
            for event in load(file)["frames"]:
                row=event["row"]
                if row["label"]!="box":
                    continue
                key=row["stem"]+".png"
                path=file.parent/"scenes"/key
                assert sha(path)==event["frame"]["sha256"][key]
                text,p=reader.read(reader.cv2.imread(str(path)),row["evidence"]["roi"])
                answer=text if p>=.95 and text else None
                code=truth[key]["target"]["id"]
                assert code
                old=row.get("printed")==code
                if previous:
                    value,confidence=previous.read(reader.cv2.imread(str(path)),row["evidence"]["roi"])
                    before=value==code and confidence>=.95
                    counts.update(steady=int(before),regressed=int(before and answer!=code))
                    if old and not before:
                        failures.append(dict(series=series,case=file.parent.name,frame=key,sha=sha(path),
                                             expected=code,observed=answer,recovered=answer==code))
                counts.update(boxes=1,previous=int(old),correct=int(answer==code),
                              wrong=int(bool(answer) and answer!=code))
                if old and answer!=code:
                    lost[code]+=1
        assert counts["boxes"]>0
        result[series]=dict(counts=counts,lost=lost)
    if previous:
        assert Counter(x["expected"] for x in failures)=={"QP00":1,"UI00":8,"NS00":6,"SS00":9}
        result.update(previous_losses=failures,recovered=sum(x["recovered"] for x in failures))
    return result


def check(root):
    m = module(root)
    import numpy as np
    from PIL import ImageFont
    from matplotlib import get_data_path
    results = []
    for size in (17,19,21):
        font = ImageFont.truetype(str(Path(get_data_path())/"fonts/ttf/DejaVuSans-Bold.ttf"),size)
        for code in ("GV00","GV0O","GVO0","GVOO","IYOO","QO16","Q016","0O16","GV0",""):
            panel = np.full((112,92,3),244,np.uint8)
            if code:
                glyph = font.getmask(code,mode="1")
                w,h = glyph.size
                y,x = (112-h)//2,(92-w)//2
                panel[y:y+h,x:x+w][np.array(glyph).reshape(h,w)>0] = 2
            value,confidence = m.read(panel,[0,0,92,112])
            results.append(dict(print=code,size=size,accepted=value if confidence>=.95 else ""))
    return dict(rows=results,wrong=[r for r in results if r["accepted"] and r["accepted"]!=r["print"]])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run = historical if "--historical" in sys.argv else check
    print(json.dumps(run(Path(sys.argv[1]).resolve()),indent=2))
