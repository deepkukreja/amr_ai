import unittest
from unittest.mock import patch
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent/"digits"))
import read_id as reader

class TestDigitReader(unittest.TestCase):
    def setUp(self):
        self.im=np.full((60,160,3),128,dtype=np.uint8)
        self.roi=(0,0,160,60)

    def test_bad_roi(self):
        for roi in ((0,0,0,40),(-1,0,20,40),(0,0,200,40),(20,10,0,0)):
            self.assertFalse(reader.digits(self.im,roi)[0])
        self.assertFalse(reader.digits(None,self.roi)[0])

    def test_missing_ink(self):
        for count in range(4):
            if count:
                self.im[24:36,12*count:12*count+6]=0
            self.assertFalse(reader.digits(self.im,self.roi)[0])

    def test_conflict_veto(self):
        with patch.object(reader,"digits",return_value=("00",.99)), patch.object(reader,"_read",return_value=("KL08",.99)):
            self.assertFalse(reader.read(self.im,self.roi)[0])

    def test_suffix_alone_is_insufficient(self):
        with patch.object(reader,"digits",return_value=("00",.99)), patch.object(reader,"_decode",return_value=[]):
            self.assertFalse(reader.read(self.im,self.roi)[0])

    def test_template_tie_is_rejected(self):
        im=np.full((100,160,3),255,dtype=np.uint8)
        for x in (25,50,80,105):
            im[42:58,x:x+8]=0
        def evidence(value,margin):
            sims=np.zeros((15,10))
            sims[:,0]=value
            sims[:,1]=value-margin
            with patch.object(reader.np,"einsum",return_value=sims):
                return reader.digits(im,(0,0,160,100))[0]
        self.assertEqual(evidence(.98,.05),"00")
        self.assertFalse(evidence(.94,.10))
        self.assertFalse(evidence(.98,.01))
        self.assertFalse(evidence(.99,0))

    def test_confident_letters_in_numeric_positions(self):
        hits=[(c,.99) for c in "KLOO"]
        with patch.object(reader,"digits",return_value=("00",.99)), patch.object(reader,"_decode",return_value=hits):
            self.assertFalse(reader.read(self.im,self.roi)[0])

if __name__=="__main__":
    unittest.main()
