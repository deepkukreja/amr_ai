# Reproduce the 2B refresh benchmark

Start with a fresh local copy of this directory and sibling warehouse_motion and warehouse_vision sources at this revision. Preserve the checked-in receipts elsewhere for comparison. Generated images, arrays, waveforms, transcripts, models and full traces stay local. Use [the prior simulation setup](../warehouse_motion/PROCEDURE.md) including the same guarded warehouse world, Jazzy and Gazebo Harmonic. Python assertions must be enabled. Use a Windows directory accessible from WSL. A free Ollama instance and free private Gazebo partition rbw_refresh_4921 are required. The tests unload their 2B model. Never use a shared active model session.

In Ubuntu 24.04 WSL with NumPy, Pillow and the perception environment with OpenCV 5 run

~~~bash
source /opt/ros/jazzy/setup.bash
(cd sim && python3 capture.py && python3 verify.py)
P=~/amr_ai/.venv/bin/python
(cd det && "$P" -B -m unittest test_track)
"$P" -B det/track.py --output det/tracks.json
"$P" -B det/track.py --output det/repeat.json
"$P" -B det/track.py --output independent.json
~~~

The 155 triplets span 1.0 to 4.0 simulated seconds in each of five separate bays. Do not merge time stamps across sequences. Verify calibration, source hashes and target poses. Keep truth.json out of model calls. Verify the tracking output against truth only after inference.

In Windows PowerShell with Python 3.11, requests, NumPy, OpenCV, Microsoft Zira Desktop and local Ollama 0.40.22 use

~~~powershell
ollama pull qwen3.5:2b-q4_K_M
python -B voice/checks.py
python -B sample.py sample.jsonl
python -B sample.py sample2.jsonl --reverse
python -B joined.py run3
python -B joined.py run4
python -B matched.py reloaded
python -B audit.py run3 run4 reloaded
~~~

The local registry digest is pinned in warehouse_motion/replay.py. Use the same operating environment for both orders and inspect results.json. The sample is every fifth frame starting at index one in each stream, restricted to tracked objects. Full and cropped queries share the target frame and track. The reduced response returns class only. The prior JSON task requests color and ID too. Both passes exclude warm-up and cached calls for timing. The two orders reuse the same 20 views for accuracy. The audit fails on any inconsistent predicted class between orders.

Each joined scenario is an independent replay, with an empty deduplication set at start. Diagnostic indices in joined.py are specific to this fixture. Run the sequence at source cadence while model inference and synthesis execute on a worker. The swap and cleared scenarios intentionally add 1.5 and 0.75 seconds of delay. The frozen control stops updates. Validate the current label, session, lifetime ID, advancing evidence and wall age again with the output lock held. Generated PCM goes only to the null sink. Each accepted line is attempted a second time to check deduplication. The matched comparison alternates standard, warm, warm, standard. Reload the model and prime on a different image each time. Exclude setup from the clock. Inspect receipt timing before interpreting a difference. The audit requires equal input hashes and zero cached tokens for these four cases.

For the optional prompt development comparison use a prior fully generated warehouse_motion dataset with specialist.json, truth.json and scenes. Set $prior to that directory.

~~~powershell
python -B latency.py $prior paired.jsonl
python -B latency.py $prior paired2.jsonl --reverse
python -B latency.py $prior classes.jsonl --classes
python -B latency.py $prior classes2.jsonl --classes --reverse
python -B profiles.py "$prior/truth.json"
~~~

Local measurements include request preparation, crop and JSON parsing. Speech delay starts at delivery of an already computed track record. Only source-paced playback of precomputed tracks has been tested. A live sensor service needs its own capture age and end-to-end deadlines.
