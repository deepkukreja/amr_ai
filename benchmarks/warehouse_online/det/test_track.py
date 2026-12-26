import unittest
import numpy as np
from track import Tracker
from geometry import evaluate

class TestTrack(unittest.TestCase):
    def setUp(self):
        self.track=Tracker('demo')
        self.first=self.step(1)
    def step(self,i,state='occupied',x=2,y=-.1,color=90,label='crate',ambiguous=False,t=None):
        return self.track.step(dict(stem=str(i),sequence='a',index=i,rgb_ns=t or i*100000000),
            dict(state=state,x_m=x,y_m=y,ambiguous=ambiguous),np.full((3,3),float(color)),label)
    def test_continuity(self):
        r=self.step(2,x=1.95,y=.02)
        self.assertEqual(r['track_id'],self.first['track_id'])
        self.assertLess(r['dx_m'],0)
        self.assertGreater(r['dy_m'],0)
    def test_resets(self):
        for opt in [dict(state='no_support'),dict(state='unverified'),dict(ambiguous=True),dict(t=100000000)]:
            self.setUp()
            self.assertIsNone(self.step(2,**opt)['track_id'])
            self.assertNotEqual(self.step(3)['track_id'],self.first['track_id'])
    def test_switch(self):
        for opt in [dict(color=170),dict(x=2.4),dict(y=.35),dict(label='box'),dict(t=400000000)]:
            self.setUp()
            self.assertNotEqual(self.step(2,**opt)['track_id'],self.first['track_id'])
    def test_invalid_inputs(self):
        for stamps,now,reason in [([1,1,1],250000002,'age'),([1,2,1],2,'unsynchronized'),([1]*3,2,'missing input')]:
            self.assertEqual(evaluate(None,None,None,1,stamps,now)['reason'],reason)

class TestPanel(unittest.TestCase):
    def test_reject_unlinked_panel(self):
        from panel import carton
        image=np.zeros((150,200,3),np.uint8)
        image[:]=[68,91,116]
        image[60:90,65:135]=145
        image[70:80,90:110]=15
        depth=np.full((150,200),2.)
        gate=dict(x_m=2.,u=[50,150],v=75)
        self.assertEqual(len(carton(image,depth,gate)),1)
        depth[:60]=3.
        self.assertFalse(carton(image,depth,gate))
        depth[:]=2.
        image[70:80,90:110]=145
        self.assertFalse(carton(image,depth,gate))
