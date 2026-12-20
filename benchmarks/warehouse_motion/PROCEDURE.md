# Repeat the paired test

Use a fresh local copy of benchmarks/warehouse_motion with the sibling warehouse_vision directory and [its environments and weights](../warehouse_vision/PROCEDURE.md). Leave captures outside Git. Preserve the named model digest in replay.py, the exact PP-OCRv5 English and YOLOE assets and the original camera geometry. Use Python 3.11 on Windows, WSL Ubuntu 24.04, Jazzy, Gazebo Harmonic, OpenCV 5.0.0 in the detector environment, NumPy and Pillow. Use the original guarded small_warehouse.sdf under ~/rbot-guarded/src. The simulator replaces the furniture. Check partitions rbw_vision_motion_819 and rbw_verification_motion_921 are free. Use a fresh directory per repeat. Python assertions must be enabled.

From the motion directory in WSL run

~~~bash
source /opt/ros/jazzy/setup.bash
(cd sim && python3 capture.py && python3 verify.py)
python3 variant.py
(cd variant/sim && python3 capture.py)
P=~/amr_ai/.venv/bin/python
$P detect.py ../warehouse_vision/det ""
$P detect.py ../warehouse_vision/det check-
$P det/static3.py specialist3.json
$P det/static3.py confirm3.json
$P det/candidate.py specialist4.json
$P det/candidate.py confirm4.json
$P variant/det/static3.py fresh.json
~~~

Use PowerShell in the same motion directory with a free Ollama instance and downloaded qwen3.5:2b-q4_K_M. The scripts unload their test model.

~~~powershell
New-Item -ItemType Directory -Force ocr
python -B ../warehouse_vision/ocr/run.py scenes ocr/results.json
python -B ../warehouse_vision/ocr/run.py scenes ocr/independent.json
python -B ../warehouse_vision/ocr/run.py variant/scenes variant/ocr/fresh.json
python -B replay.py forward det/baseline.json ocr/independent.json forward.json
python -B replay.py reverse det/candidate.json ocr/results.json reverse.json
python -B corridor.py aisle det/candidate.json ocr/results.json aisle.json
python -B corridor.py reverse-aisle det/baseline.json ocr/independent.json reverse-aisle.json
python -B corridor.py specialist det/specialist3.json ocr/results.json specialist.json
python -B corridor.py reverse-specialist det/confirm3.json ocr/independent.json reverse-specialist.json
Push-Location variant
python -B ../corridor.py specialist det/fresh.json ocr/fresh.json specialist.json
python -B ../corridor.py reverse-specialist det/fresh.json ocr/fresh.json reverse-specialist.json
Pop-Location
python -B -m unittest test_gate
python -B verify.py
python -B independent.py
python -B fast.py
~~~

Only verification reads truth. The scripts expect a frozen regression fixture. Investigate changed outputs rather than modifying thresholds. Compare raw predictions, gated historical fields, and eligibility at delivery separately. Each model pass begins with an excluded warm-up. Check the uncached count in verified.json. fast.py times resident inputs and injects fault controls. Run it separately from the model for consistent timing. No live ROS subscription or robot command interface is attached.
