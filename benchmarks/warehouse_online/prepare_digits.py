"""Assemble a private test directory from the pinned sources."""
from pathlib import Path
from shutil import copyfile
import recovery_review
from digit_review import PIN

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    base=Path(__file__).resolve().parent
    dest=base/"digits"
    for name in ("listen.py","retry.py","run.py","speech.py","phonetic_score.py","quad_voice.ps1"):
        copyfile(base/"adaptive"/name,dest/name)
    recovery_review.PIN=PIN
    recovery_review.validate_sources(dest)
