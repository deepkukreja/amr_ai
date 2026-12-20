# Paired warehouse vision check

This is a development set in a stationary synthetic warehouse. Separate the Gazebo pixel producer, CPU perception and local GPU response. Inference consumes saved pixels. No control, speech, remote service or physical robot is attached. Keep images, truth, model weights, logs and generated run files local.

## Prepare a fresh directory

Use an empty copy of this directory. The tested Windows host uses Python 3.11 with requests, psutil and OpenCV, Ollama 0.40.22 and an RTX 4060 Laptop GPU. Linux commands run from the same directory in Ubuntu 24.04 WSL. Have the [guarded world](https://github.com/deepkukreja/robot-buildworks-simulation/blob/928b6924260c700954e4a310fe3a01ccd986b02f/src/simulation/rlai_gazebo/worlds/small_warehouse.sdf) under ~/rbot-guarded/src. Source SHA-256 4c5e24e663582d26074f5a0eb3fbdc511143e66a768bad2e194e767441f7eda6. Check that the rbw_vision_ab_613 Gazebo partition is free. Use Gazebo Harmonic with Python transport13, msgs10, Pillow and DejaVu Sans Bold.

~~~bash
source /opt/ros/jazzy/setup.bash
(cd sim && python3 capture.py)
~~~

The generator replaces the original furniture with simple warehouse geometry, creates static target and label shapes, and records the first eligible image at or after one second of simulation. Retain truth.json separately. The selection rule is the sole foreground item or the left item in a pair. Pixel regions are approximate. Use only English uppercase IDs. Do not infer general performance from this set.

## Produce and repeat perception inputs

In the WSL perception environment with Ultralytics and its YOLOE dependencies, run the following. Allow official YOLOE-26s segmentation and MobileCLIP2-B assets to be acquired on first use. The detector uses seven fixed English prompts and a confidence cutoff of 0.25. A blank detection array remains blank.

~~~bash
python -B det/run.py results.json
python -B det/run.py independent.json
~~~

In a dedicated Windows Python environment, install RapidOCR 3.4.2 and ONNX Runtime 1.22.1 plus dependencies. Place the two PP-OCRv5 ONNX files from RapidOCR's model registry next to ocr/run.py. The script checks both SHA-256 values. Use CPU execution. In PowerShell run

~~~powershell
python -B ocr/run.py scenes ocr/results.json
python -B ocr/run.py scenes ocr/independent.json
python join.py det/results.json ocr/results.json hints.json
python join.py det/independent.json ocr/independent.json repeat.json
ollama pull qwen3.5:2b-q4_K_M
ollama pull qwen3.5:4b
ollama list
New-Item -ItemType Directory pilot
python pilot.py hints.json pilot/forward 2b-q4_K_M 4b
python compare.py hints.json forward 2b-q4_K_M 4b
python compare.py repeat.json reverse 4b 2b-q4_K_M
python score.py forward2b-q4_K_M.jsonl forward4b.jsonl reverse2b-q4_K_M.jsonl reverse4b.jsonl
python audit.py
$env:VISION_WSL_PYTHON = (wsl.exe --exec bash -lc 'echo ~/amr_ai/.venv/bin/python').Trim()
python -B pipeline.py
python summarize.py
~~~

Use unoccupied local Ollama models. Each run unloads its own model. Verify manifest digests against the results before comparing. The model receives full RGB, detector output, OCR text, polygons and scores, with no filenames or truth. The first request uses the last image in the upcoming order and is excluded from warm summaries. Each of the eight images then appears once per pass. The second pass reverses model and image order. Host elapsed time includes image encoding, local request, generation and JSON parsing. Sensor age, speech and operator delivery are outside the measurement. The API memory figure is sampled loaded VRAM, not a system peak. CPU working sets and WSL RSS have different accounting. Do not add their peaks.

Score the exact target class, basic color and case-sensitive ID with explicit nulls. A different neighboring label is a failure. Check both individual fields and all fields on the same image. The separate audit checks source hashes, detector and OCR repeats, OCR placement and prompt consistency, and compares parsed responses with the target dictionary. Do not run assertions with Python optimization enabled.

The measured WSL environment used torch 2.11.0+cu128 and Ultralytics 8.4.156. Set VISION_WSL_PYTHON to the absolute Linux interpreter path. Run from a Windows directory mounted in WSL. The serial pipeline initializes each worker on a full pass before sampling. The audit and summary enforce the observed regression outcomes on this frozen fixture. A changed detector, engine, or generated scene may fail these checks. Use a fresh output directory and review any mismatch.
