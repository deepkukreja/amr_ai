"""Generate a second motion capture source without touching the original."""
from pathlib import Path
from shutil import copyfile

root = Path("variant")
root.mkdir()
for name in ("sim", "det", "ocr"):
    (root/name).mkdir()
source = Path("sim/capture.py").read_text()
for old, new in [
    ("rbw_vision_motion_819", "rbw_verification_motion_921"),
    ("warehouse-vm-", "warehouse-variant-"),
    ("-2.5 if j==1", "2.5 if j==1"),
    ('"0 1" if j==1', '"0 -1" if j==1'),
    ('[],-1.25,0,".32 0"', '[],-1.10,0,".32 0"'),
    ('"blue","KD63"', '"green","VF26"'),
    ('"brown","PN47"', '"brown","MB85"'),
    ('"orange",None', '"yellow",None'),
]:
    assert source.count(old)==1, old
    source = source.replace(old,new)
(root/"sim/capture.py").write_text(source)
copyfile("det/static3.py", root/"det/static3.py")
