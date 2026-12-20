"""Measure sequential CPU detector, CPU OCR and GPU chat from saved Gazebo RGB."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def worker(kind):
    import contextlib
    import runpy
    import tempfile
    import psutil
    root = Path.cwd()
    with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(sys.stderr):
        dest = str(Path(temp) / "init.json")
        if kind == "det":
            sys.argv = ["run.py", dest]
            obj = runpy.run_path(str(root/"det/run.py"))
            def infer(p):
                boxes = obj["model"].predict(str(p), **obj["opts"])[0].boxes
                return [dict(label=obj["labels"][int(i)], score=s, xyxy=b)
                        for b, s, i in zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist(), strict=True)]
        else:
            sys.argv = ["run.py", "scenes", dest]
            obj = runpy.run_path(str(root/"ocr/run.py"))
            def infer(p):
                r = obj["engine"](obj["cv2"].imread(str(p)), use_cls=False)
                return [] if r.boxes is None else [
                    dict(polygon=b.tolist(), text=s, confidence=float(c))
                    for b, s, c in zip(r.boxes, r.txts, r.scores, strict=True)]
        for name in sys.stdin:
            p = root/"scenes"/Path(name.strip()).name
            output = infer(p)
            print(json.dumps([hashlib.sha256(p.read_bytes()).hexdigest(), output,
                              psutil.Process().memory_info().rss]), file=sys.__stdout__, flush=True)


if __name__ == "__main__" and len(sys.argv) > 1:
    worker(sys.argv[1])
    sys.exit()

from compare import run


class Inputs(dict):
    def __getitem__(self, name):
        ref = super().__getitem__(name)
        self.start = time.perf_counter()
        samples = []
        actual = {}
        for child, key in zip(children, ("detector", "printed_text")):
            child.stdin.write(name + "\n")
            child.stdin.flush()
            while True:
                raw = child.stdout.readline()
                if not raw:
                    raise RuntimeError("worker exited")
                if raw.startswith('["'):
                    break
            digest, values, rss = json.loads(raw)
            if digest != ref["sha256"] or values != ref["observations"][key]:
                raise ValueError(name)
            samples.append((key, rss, time.perf_counter() - self.start))
            actual[key] = values
        self.metrics = samples
        return dict(sha256=digest, observations=actual)


if __name__ == "__main__":
    inputs = Inputs(json.loads(Path("repeat.json").read_text()))
    children = []
    try:
        for cmd in (["wsl.exe", "--exec", os.environ["VISION_WSL_PYTHON"], "-B", "pipeline.py", "det"],
                    [sys.executable, "-B", "pipeline.py", "ocr"]):
            children.append(subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
        # Both workers initialize and perform a complete regression pass before timing.
        inputs[sorted(inputs)[0]]
        for tag in ("2b-q4_K_M", "4b"):
            run("qwen3.5:" + tag, inputs, "pipeline" + tag + ".jsonl", False)
    finally:
        for child in children:
            child.stdin.close()
            child.wait(timeout=60)
