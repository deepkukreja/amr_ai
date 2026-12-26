import unittest
import numpy as np
from panel import contact_span,carton


class Contact(unittest.TestCase):
    def setUp(self):
        self.g=dict(surfaces=1,support=21,v=135,u=[180,207],x_m=2.51,state="occupied")
        self.z=np.full((270,480),7.0)
        self.hsv=np.zeros((270,480,3),np.uint8)
        for x in (89,343):
            self.z[75:210,x-10:x+111]=2.49
            self.hsv[75:210,x-10:x+111]=[15,105,130]
            self.hsv[122:161,x:x+96]=[0,0,248]
            self.hsv[131:150,x+23:x+36]=[0,0,0]

    def detect(self,**changes):
        return carton(None,self.z,self.g|changes,self.hsv,connected=True)

    def test_near_edge(self):
        self.assertEqual(carton(None,self.z,self.g,self.hsv),[])
        self.assertEqual(self.detect(),[[89,83,185,200]])
        self.assertEqual(self.g["u"],[180,207])

    def test_gap_and_ambiguity(self):
        self.z[:,155:160]=np.nan
        self.assertEqual(self.detect(),[])
        self.z[:,155:340]=2.49
        self.assertEqual(len(self.detect()),2)  # Caller rejects multiple candidates.

    def test_no_carry(self):
        self.assertFalse(self.detect(ambiguous=True))
        self.assertFalse(self.detect(surfaces=2))
        self.assertFalse(self.detect(support=0))
        self.z[:]=7
        self.assertIsNone(contact_span(self.z,self.g))
        self.assertFalse(self.detect())
