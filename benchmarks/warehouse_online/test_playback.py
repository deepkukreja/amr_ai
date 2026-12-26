"""Deterministic PCM cancellation tests with a real silent sink."""
from pathlib import Path
import sys
import tempfile
import unittest
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"warehouse_refresh"/"voice"))
from voice import Voice

def frame(i,**changes):
    return dict(session="run",sequence="aisle",track_id="first",label="box",stem=str(i),
                source_ns=1000000000+i*100000000,state="occupied",x_m=1.2)|changes

class Playback(unittest.TestCase):
    def exercise(self,mode):
        now=0
        def render(path,text):
            nonlocal now
            with wave.open(str(path),"wb") as w:
                w.setparams((1,2,22050,0,"NONE",""))
                w.writeframes(b"xx"*22050)
            now+=100000000
            voice.observe(frame(1))
        def sleep(seconds):
            nonlocal now
            now+=round(seconds*1e9)
            n=now//100000000
            if now%100000000 or mode=="silence":
                return
            if n==3:
                if mode=="missing":
                    voice.observe(None)
                    return
                if mode=="clear_return":
                    voice.observe(frame(3,state="no_support"))
                    voice.observe(frame(4))
                    return
                change={"clear":{"state":"no_support"},"replacement":{"track_id":"second"},
                        "class":{"label":"crate"},"reset":{"continuity":"new"},
                        "frozen":{"source_ns":1200000000},"late":{"age_ms":251},
                        "session":{"session":"another"}}.get(mode,{})
                voice.observe(frame(n,**change))
            else:
                voice.observe(frame(n))
        with tempfile.TemporaryDirectory() as out:
            voice=Voice(out,renderer=render,clock=lambda:now,sleep=sleep,pace=True)
            voice.observe(frame(0))
            result=voice.dispatch(frame(0),"Box.")
            self.assertEqual(voice.dispatch(frame(0),"Box.")["reason"],"duplicate")
            self.assertEqual(result["motion_requests"],0)
            self.assertFalse(voice.playing)
            self.assertFalse(voice.pending)
            return result

    def test_loss_during_playback(self):
        for fault in ["missing","clear","clear_return","replacement","class","reset","frozen","late","session"]:
            with self.subTest(fault=fault):
                r=self.exercise(fault)
                self.assertEqual(r["reason"],"track_lost")
                self.assertEqual(r["bytes"],8820)
                self.assertFalse(r["completed"])
                self.assertEqual(r["stop_ns"],300000000)
                self.assertTrue(all(c["at_ns"]<300000000 for c in r["chunks"]))

    def test_silence(self):
        r=self.exercise("silence")
        self.assertEqual(r["reason"],"expired")
        self.assertEqual(r["chunks"][-1]["age_ms"],240)
        self.assertEqual(r["stop_ns"]-r["dispatch_ns"],260000000)

    def test_stable(self):
        r=self.exercise("stable")
        self.assertEqual(r["reason"],"accepted")
        self.assertEqual(r["sent_sha256"],r["pcm_sha256"])
        self.assertEqual(len(r["chunks"]),50)

if __name__=="__main__":
    unittest.main()
