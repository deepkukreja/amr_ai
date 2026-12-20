"""Keep Windows speech loaded. Each request produces a new file, never device audio."""
import json
from pathlib import Path
import subprocess
import threading
import time


class Warm:
    def __enter__(self):
        code = Path(__file__).with_name("worker.ps1").read_text(encoding="ascii")
        self.process = subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",code],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        if self.process.stdout.readline().strip() != "ready":
            raise RuntimeError("speech worker failed")
        return self

    def __exit__(self, *args):
        self.process.stdin.close()
        self.process.wait(timeout=15)
        self.process.stdout.close()

    def render(self,path,text):
        self.process.stdin.write(json.dumps(dict(path=str(path),text=text))+"\n")
        self.process.stdin.flush()
        if self.process.stdout.readline().strip() != "done":
            raise RuntimeError("synthesis failed")


class Advance:
    """Wait at most 250 ms for another sample. Voice rechecks it inside its own lock."""
    def __init__(self, worker):
        self.worker = worker
        self.arrived = threading.Event()

    def __call__(self, path, text):
        self.worker.render(path,text)
        self.arrived.clear()
        self.arrived.wait(.25)
