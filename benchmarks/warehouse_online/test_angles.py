"""Device-free guard, pronunciation, and negative panel checks."""
from pathlib import Path
import sys
import json
import unittest
from itertools import product
from string import ascii_uppercase
import cv2
import numpy as np

ROOT=Path(__file__).resolve().parent/"angles"
sys.path.insert(0,str(ROOT))
from panel import carton
from speech import phrase
from phonetic_score import decode
from duplicate_guard import StartGuard

class Gates(unittest.TestCase):
    def test_words(self):
        for a,b in product(ascii_uppercase,repeat=2):
            for n in range(100):
                s=f"{a}{b}{n:02d}"
                self.assertEqual(decode(phrase(s)),s)
        for s in ("Alpha Beta double zero","Golf India double","Echo Echo double one",
                  "Echo Echo zero","Foxtrot Papa double 00","India double zero"):
            self.assertIsNone(decode(s))

    def test_fragment(self):
        seen=StartGuard()
        def attempt(track,code,count=1,age=5):
            a=dict(session="session",sequence="sequence",track_id=track,printed=code,
                   state="occupied",label="box",continuity="new",source_ns=1,due=1,
                   confidence=.96,age_ms=age,x_m=2.5)
            b=dict(a,continuity="continued",source_ns=100000001,due=100000001)
            return seen.first_write(a,b,110000001,lambda:count)
        self.assertEqual(attempt("a","AB00",age=251),"unknown")
        self.assertEqual(attempt("a","AB00",0),"silent")
        self.assertEqual(attempt("a","AB00"),"started")
        self.assertEqual(attempt("b","AB00"),"duplicate")
        self.assertEqual(attempt("c","CD00"),"started")

def check_masks(base):
    hits=0
    for folder in sorted(base.glob("quadL*4")):
        if "split" in folder.name: continue
        data=json.loads((folder/"receipt.json").read_bytes())
        for e in data["frames"]:
            r=e["row"]
            g=r["evidence"]
            if not g.get("carton_panel"): continue
            im=cv2.imread(str(folder/"scenes"/(r["stem"]+".png")))
            depth=np.load(folder/"depth"/(r["stem"]+".npy"))
            snap=depth.copy()
            assert carton(im,depth,g,connected=True)==[g["roi"]]
            assert np.array_equal(depth,snap,equal_nan=True)
            assert not carton(im,depth+.5,g,connected=True)
            for change in (dict(surfaces=2),dict(support=2),dict(ambiguous=True)):
                assert not carton(im,depth,dict(g,**change),connected=True)
            hits+=1
    assert hits>0
    print("Verified panel positives",hits,"and negatives",4*hits)

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    if len(sys.argv)>1:check_masks(Path(sys.argv.pop()))
    unittest.main()
