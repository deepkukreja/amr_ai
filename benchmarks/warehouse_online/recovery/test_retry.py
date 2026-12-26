import unittest
from concurrent.futures import Future
from retry import Attempts

class TestRetry(unittest.TestCase):
    def setUp(self):
        self.a=Attempts()
        self.r=dict(printed="AB12",session="run",sequence="s4",track_id="one",
                    label="box",age_ms=110,source_ns=1000000000)
        self.next=self.r|dict(source_ns=1200000000)
        self.f=Future()
        self.assertTrue(self.a.eligible(self.r))
        self.a.remember(self.r,self.f)

    def test_reacquisition(self):
        self.assertFalse(self.a.eligible(self.next))
        self.f.set_result(dict(status="id_changed_or_unreadable",chunks=[]))
        for change in (dict(printed=None),dict(label="unknown obstruction"),dict(age_ms=251),
                       dict(track_id=None),dict(source_ns=1000000000)):
            self.assertFalse(self.a.eligible(self.next|change))
        self.assertTrue(self.a.eligible(self.next))
        self.a.remember(self.next,self.f)
        self.assertFalse(self.a.eligible(self.next|dict(source_ns=1300000000)))

    def test_interrupted(self):
        self.f.set_result(dict(status="lost",chunks=[[1]]))
        self.assertFalse(self.a.eligible(self.next))
        self.assertTrue(self.a.eligible(self.next|dict(track_id="two",printed="CD34")))

    def test_completed(self):
        self.f.set_result(dict(status="finished",chunks=[[1]]))
        self.assertFalse(self.a.eligible(self.next))

    def test_disagreement(self):
        self.f.set_result(dict(status="disagreement",chunks=[]))
        self.assertFalse(self.a.eligible(self.next))

if __name__=="__main__":
    unittest.main()
