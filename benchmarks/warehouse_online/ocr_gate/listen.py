"""Blind transcription of the trimmed samples sent to the null sink."""
import sys,json,wave,hashlib
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
import torch,whisper
torch.set_num_threads(3)
model=whisper.load_model(sys.argv[1],device='cpu')
root=Path(__file__).parent
out={}
for n in sys.argv[2:]:
    for r in json.loads((root/n/'receipt.json').read_bytes())['replies']:
        if r['status']!='finished' or r['sha'] in out:continue
        path=root/n/(r['origin']+'.wav')
        assert hashlib.sha256(path.read_bytes()).hexdigest()==r['sha']
        with wave.open(str(path)) as w:
            a,b=r['trim']
            x=np.frombuffer(w.readframes(w.getnframes()),'<i2')[a:b].astype(np.float32)/32768
            y=resample_poly(x,16000,w.getframerate())
        out[r['sha']]=model.transcribe(y,language='en',temperature=0,fp16=False,condition_on_previous_text=False)['text'].strip()
print(json.dumps(out,indent=2))
