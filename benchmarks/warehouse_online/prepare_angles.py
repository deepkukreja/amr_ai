"""Assemble frozen shared modules for a private angle experiment."""
from pathlib import Path
from shutil import copyfile
from prepare_repeat import prepare
from angle_review import PIN,ZERO_PIN
import recovery_review

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Assertions required")
    base=Path(__file__).resolve().parent
    prepare(base)
    dest=base/"angles"
    copyfile(base/"digits"/"read_id.py",dest/"read_id.py")
    for k in ("speech.py","phonetic_score.py","quad_voice.ps1"):
        copyfile(base/"adaptive"/k,base/"digits"/k)
    for k in ("retry.py","listen.py","quad_voice.ps1"):
        copyfile(base/"adaptive"/k,dest/k)
    copyfile(base/"duplicate_guard.py",dest/"duplicate_guard.py")
    recovery_review.PIN=PIN
    recovery_review.validate_sources(dest)
    follow=base/"zeros"
    for name in ("run.py","producer.py","panel.py","speech.py","phonetic_score.py",
                 "retry.py","read_id.py","listen.py","duplicate_guard.py"):
        copyfile(dest/name,follow/name)
    recovery_review.PIN=ZERO_PIN
    recovery_review.validate_sources(follow)
