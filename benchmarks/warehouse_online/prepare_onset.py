"""Assemble paired runners in a private copy after prepare_angles.py."""
from pathlib import Path
from shutil import copyfile
from onset_review import verify

if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    base = Path(__file__).resolve().parent
    for group in ("onset_base", "onset"):
        root = base/group
        if any(root.glob("quad*/receipt.json")):
            raise FileExistsError("Use a fresh copy without receipts")
        for name in ("panel.py", "speech.py", "phonetic_score.py", "listen.py", "retry.py",
                     "quad_voice.ps1", "duplicate_guard.py", "read_id.py"):
            copyfile(base/"zeros"/name, root/name)
        for name in ("geometry.py", "specialist.py", "track.py"):
            copyfile(base/"det"/"fast"/name, root/name)
        if group == "onset_base":
            copyfile(base/"zeros"/"run.py", root/"run.py")
            for name in ("producer.py","variants.json"):
                copyfile(base/"onset"/name, root/name)
        verify(root)
