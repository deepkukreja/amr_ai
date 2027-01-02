"""Prepare private bench files after prepare_glyph.py. Never touch existing results."""
from pathlib import Path
from shutil import copyfile
from steady_review import verify
from unseen_review import load

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    base=Path(__file__).resolve().parent
    target=base/"steady_blind"
    if any(target.glob("quad*/receipt.json")):
        raise FileExistsError("Use a fresh copy")
    for name in load(base/"steady-pins.json"):
        if not (target/name).exists():
            copyfile(base/"glyph_blind"/name,target/name)
    # Restore the frozen terminal blank line removed for repository hygiene.
    reader=target/"read_id.py"
    data=reader.read_bytes().replace(b"\r\n",b"\n")
    if data.endswith(b"return text,q\n"):
        reader.write_bytes(data+b"\n")
    verify(target)
