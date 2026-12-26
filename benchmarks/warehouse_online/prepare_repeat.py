"""Assemble the repeated-character runner from the tested shared sources."""
from pathlib import Path
from shutil import copyfile
import recovery_review

def prepare(base):
    dest=base/"repeats"
    for name in ("listen.py","retry.py"):
        copyfile(base/"recovery"/name,dest/name)
    copyfile(base/"overlap"/"producer.py",dest/"producer.py")
    runner=(base/"clarity"/"run.py").read_text().replace("Zira","David")
    (dest/"run.py").write_bytes(runner.encode())
    for name in ("speech.py","phonetic_score.py"):
        copyfile(base/"clarity"/name,dest/name)
    from repeat_review import PIN
    recovery_review.PIN=PIN
    recovery_review.validate_sources(dest)
    follow=base/"adaptive"
    for name in ("listen.py","retry.py","producer.py","run.py","speech.py","phonetic_score.py","quad_voice.ps1"):
        copyfile(dest/name,follow/name)
    recovery_review.PIN="b8ea2088f0d243a6704da7a96b2aec78bf9289e8769f58a2357f1003d203a53a"
    recovery_review.validate_sources(follow)

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Enable assertions")
    prepare(Path(__file__).resolve().parent)
