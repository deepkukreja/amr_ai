"""Replay isolated moving-carton evidence with the old and frozen recognizers."""
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import onset_review as audit
from unseen_review import tracker_pass, load, sha

NAMES = [f"quadN{i}4" for i in range(6)] + ["quadNsplit4","quadNhold4"]


def module(path):
    spec = importlib.util.spec_from_file_location("reader", path/"read_id.py")
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def verify(root):
    pins = load(Path(__file__).with_name("glyph-pins.json"))
    for name,digest in pins.items():
        data = (root/name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == digest, name
    config = load(root/"variants.json")
    assert list(config) == NAMES
    pair = config[NAMES[0]]["ids"]
    assert len(set(pair)) == 2 and any(x.endswith("00") for x in pair)
    assert any(not x.endswith("00") and set(x[:2]) & set("OQ") for x in pair)
    audit.NAMES, audit.PIN = NAMES, pins["variants.json"]


def compare(root, development):
    before = module(root.parent/"onset")
    after = module(root)
    stats = defaultdict(Counter)
    receipts = {}
    for name in NAMES[:6]:
        folder = root.parent/"onset"/name.replace("quadN","quadM") if development else root/name
        receipts[folder.name] = sha(folder/"receipt.json")
        frames = load(folder/"receipt.json")["frames"]
        truth = load(folder/"truth.json")
        assert len(frames)==35
        for e in frames:
            row = e["row"]
            key = row["stem"]+".png"
            if row["label"] != "box":
                assert not row.get("printed")
                continue
            path = folder/"scenes"/key
            assert sha(path) == e["frame"]["sha256"][key]
            im = cv2.imread(str(path))
            roi = row["evidence"]["roi"]
            values = []
            for reader in (before, after):
                text, confidence = reader.read(im,roi)
                values.append(text if confidence>=.95 and re.fullmatch("[A-Z]{2}[0-9]{2}",text) else None)
            old, new = values
            assert row.get("printed") == (old if development else new)
            code = truth[key]["target"]["id"]
            assert code
            d = stats[code]
            d.update(boxes=1, old_correct=int(old==code), new_correct=int(new==code),
                     wrong=int(bool(new) and new!=code), lost=int(old==code and new!=code))
    return dict(counts=stats,receipts=receipts)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    root = Path(sys.argv[2]).resolve()
    verify(root)
    op = sys.argv[1]
    if op=="track":
        out = tracker_pass(root,NAMES,local_tracker=True)
    elif op=="development":
        out = compare(root,True)
    elif op=="score":
        out = audit.score(root,load(Path(sys.argv[3])),load(Path(sys.argv[4])))
        out["matched_frames"] = compare(root,False)
    else:
        raise ValueError(op)
    print(json.dumps(out,indent=2))
