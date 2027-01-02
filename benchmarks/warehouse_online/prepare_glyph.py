"""Reconstruct the frozen fixtures after prepare_angles and prepare_onset."""
from pathlib import Path
from shutil import copyfile
import glyph_review
import onset_review

if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    base = Path(__file__).resolve().parent
    for name in ("onset_more","onset_base_more","glyph_blind"):
        target = base/name
        if any(target.glob("quad*/receipt.json")):
            raise FileExistsError("Use a fresh output directory")
        for filename in ("panel.py","speech.py","quad_voice.ps1","phonetic_score.py","geometry.py",
                         "track.py","retry.py","duplicate_guard.py","specialist.py","listen.py","run.py"):
            source = "onset_base" if name=="onset_base_more" else "onset"
            copyfile(base/source/filename,target/filename)
        if name=="glyph_blind":
            glyph_review.verify(target)
            continue
        copyfile(base/"onset"/"read_id.py",target/"read_id.py")
        if name=="onset_base_more":
            for filename in ("producer.py","variants.json"):
                copyfile(base/"onset_more"/filename,target/filename)
        onset_review.PIN="d09507140a486b810d97e1d1bf31d4a4ffffb45e174a6ee96374e5c38ca146a9"
        onset_review.verify(target)
