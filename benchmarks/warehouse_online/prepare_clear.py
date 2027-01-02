"""Assemble the private moving trials from the prior prepared sources."""
from pathlib import Path
from shutil import copyfile
from steady_review import verify
from unseen_review import load

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    base=Path(__file__).resolve().parent
    target=base/"clear_blind"
    if any(target.glob("quad*/receipt.json")):
        raise FileExistsError("Use a fresh copy")
    for name in load(base/"clear-pins.json"):
        if not (target/name).exists():
            copyfile(base/"steady_blind"/name,target/name)
    # Git stores these two sources without their frozen terminal blank line.
    for name in ("read_id.py","quad_voice.ps1"):
        path=target/name
        data=path.read_bytes().replace(b"\r\n",b"\n")
        if not data.endswith(b"\n\n"):
            path.write_bytes(data+b"\n")
    verify(target)
    old=base/"clear_base"
    old.mkdir(exist_ok=True)
    if any(old.glob("quad*/receipt.json")):
        raise FileExistsError("Use a fresh baseline directory")
    for name in load(base/"clear-pins.json"):
        source=target if name in ("producer.py","variants.json") else base/"steady_blind"
        copyfile(source/name,old/name)
    verify(old)
