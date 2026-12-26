"""Unit checks for confidence, abstention and conflicting evidence."""
from unittest import TestCase, main
from unittest.mock import patch
import sys
from pathlib import Path

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent/"repeats"))
import read_id as reader

FRAME=np.zeros((40,40,3),dtype=np.uint8)
ROI=[0,0,40,40]

def chars(text,p=.98):
    return [(c,p) for c in text]

class ReadGate(TestCase):
    def read(self,crops,numeric=("00",.99)):
        with patch.object(reader,"_decode",side_effect=crops), patch.object(reader,"_numeric_pair",return_value=numeric):
            return reader.read(FRAME,ROI)[0]

    def test_clear(self):
        self.assertEqual(self.read([chars("TT11")]),"TT11")

    def test_low_confidence_suffix(self):
        sample=chars("RR")+chars("OO",.51)
        self.assertEqual(self.read([sample,sample]),"RR00")
        self.assertFalse(self.read([sample,sample],("",0)))

    def test_reject_conflicting_prefix_and_digit(self):
        first=chars("JJ")+chars("OO",.5)
        self.assertFalse(self.read([first,chars("JM")+chars("OO",.51)]))
        self.assertFalse(self.read([first,chars("JJ7")+chars("O",.51)]))

    def test_insufficient_or_out_of_format(self):
        bad=chars("HHOO")
        self.assertFalse(self.read([bad,bad]))
        low=chars("HHOO",.94)
        self.assertFalse(self.read([low,low]))
        self.assertFalse(self.read([bad[:2],bad[:2]]))
        self.assertEqual(reader.read(FRAME,[0,0,50,50]),("",0.))

    def test_two_numeric_views(self):
        def runs(a,b):
            with patch.object(reader,"_infer",return_value=[a,b]),patch.object(reader,"_hits",side_effect=lambda x:x):
                return reader._numeric_pair(FRAME,ROI)[0]
        self.assertEqual(runs(chars("00"),chars("00")),"00")
        self.assertFalse(runs(chars("00"),chars("00",.94)))
        self.assertFalse(runs(chars("00"),chars("09")))

if __name__=="__main__":
    main()
