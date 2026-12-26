# Moving warehouse speech bench

Use the parent warehouse_online setup on Windows with Ollama running, Zira Desktop and WSL Jazzy/Harmonic. Install Python dependencies in both environments as described there. Reserve one simulator and GPU slot. Use a writable copy of the benchmarks tree. From warehouse_online in PowerShell, with unused run names and no Python optimization, run

```powershell
python -B live/run.py joined4 joined1 joinedhold4
python -B live/audit_live.py joined4 joined1 joinedhold4
```

The final digit selects one moving bay from the warehouse fixture. 4 is two successive cartons and 1 is a crossing obstruction. The hold variant waits up to three seconds for the same class on a different track before checking the original answer. Require its replacement observation, zero old chunks and a completed new message. Inspect results for missing triggers or interruptions even when integrity checks pass. The script unloads the model. No motion interface or physical audio. Do not commit run directories.

Each run uses one moving co-located RGB-D and LiDAR rig in an isolated server with target real time factor 1. Windows sends a timestamp every 5 ms. The latest timestamp already received at the last modality callback is a conservative start bound on the Windows clock. Initial ping offset is diagnostic only. Delay starts at that bound for the triggering continued observation. First-visible delay starts at the first sampled corridor presence in the measured window. These omit simulator generation before callbacks, model startup and acoustic latency. 35 synchronized triples per run at 10 Hz simulation time. Observed wall rate 8.69–8.79 Hz. About 1.09 m travel each. Raw sensor files stay in Linux memory during processing and are archived locally after. Truth is used only in the post-run audit.

Qwen3.5 2B Q4_K_M digest 1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7 uses the fast detector hint and current crop. Zira synthesizes the candidate word concurrently, after unrelated warmup. Only exact agreement permits playback. Zero padding is trimmed with 20 ms margins. Each paced null write checks the origin remains in Voice history, source progression, current session, sequence, label, track and age up to 250 ms. One attempt per track. Identity continuity is sampled. Changes between observations or during a chunk are possible. The audit requires the same simulated identity through the first sample after completion.

See results.json. All four started messages finished, with 304–647 ms onset and 994–1612 ms completion from trigger. Median onset 542 ms and median completion 1232 ms. From first sampled presence 1323–1727 ms. Two disagreements and the held obsolete reply produced no chunks. The same words with untrimmed padding would take another 730 ms for Box and 775 ms for Obstruction. Prior paced virtual median completion was 1975 ms for five successes out of twelve. Different workloads and sample sizes preclude a controlled speedup claim.

Early trials experienced file transfer backlog, clock mismatch, one interrupted carton and a control without a post-finish sample. The final runs extend capture by 400 ms and use pre-callback Windows timing. This small test does not guarantee completion, intelligibility, four simultaneous cameras, live navigation or target board performance.

## Four-camera repeat

From warehouse_online in Windows PowerShell use a fresh output prefix beginning with quad, e.g.

```powershell
python -B live/run.py quadRepeat4 quadRepeat1 quadRepeathold4
wsl -e python3 -B live/quad_check.py quadRepeat4 quadRepeat1 quadRepeathold4
```

Allow one isolated slot. The producer uses Gazebo partition rbw_live_48266 and Linux tmpfs before archiving locally. Keep all generated folders private. The WSL audit uses the same detector dependencies as the producer. To audit the retained runs only, use quadD4 quadD1 quadDhold4 quadC1 as arguments to quad_check.py. See [results](quad-results.json) and [development receipts](quad-development.json).

The quad prefix selects a moving Gazebo sensor model with four cameras and one LiDAR. Front RGB-D is 480 by 270 with focal length 300 pixels and center (240,135). LiDAR is level and co-located with the front sensor at 0.70 m. The three 320 by 192 RGB cameras have horizontal FOV 1.45 radians and relative positions and yaws in producer.py. Side and rear images are synchronized, hashed, archived and required to advance. Qwen classifies the front crop only. This is a simulated workload fixture with a velocity plugin, outside navigation and hardware calibration.

All six messages must have identical source time. Use the earliest Windows heartbeat bound across the six callbacks for age. Check every 20 ms block and check again at the end. Keep the 250 ms limit. Generate fresh Zira at rate +3. When the detector reports an unknown obstruction and Qwen disagrees, permit only the generic word Obstruction after four observations with the same lifetime and a single supported surface. A disagreement cannot supply a specific name. The crossing produced a crate prediction, which was withheld. The old carton held until a new carton appeared emitted zero blocks. No motion or audible output.

The WSL audit replays the detector and crop hashes, checks distinct images across all four streams and reconstructs serial drain including late writes. Require both ground-truth pose identity and the same uninterrupted track through the first sample at or after drain. This is an offline acceptance check. It cannot prove continuous identity between samples or device latency.

D runs cover 105 exact sets, 35 per run, 10 Hz simulation time and 8.59–9.00 Hz wall time. Four of four starts finished in 113 blocks. Median first sampled presence to onset was 710 ms and to drain 1257 ms. From the later trigger those medians were 489 and 1028 ms. Post-drain confirmation followed by 61–95 ms. First presence is limited to the measured window. The extra C1 crossing was a separate higher resolution test.

Earlier outcomes matter. A4 at 960 by 540 front failed freshness with silent output and a blank rear view. Rear landmarks were added. At 640 by 360 front and 480 by 288 side/rear, B4 lost the first track at post-drain confirmation despite a complete sink write. B1 suppressed a class conflict and missed the crossing. Bhold4 was a development control. C4 and Chold4 cut off after 6 and 23 blocks under load. C1 passed with generic speech. The final D profile reduces resolution. These trials do not establish a guaranteed deadline or physical intelligibility.
## Offline panel timing on the saved quad runs

Run from warehouse_online with the local RapidOCR 3.4.2 and ONNX Runtime 1.22.1 asset folder containing deps and the two pinned ONNX files named in panel_read.py. The classifier asset was already local. Use a new output name each time.

```powershell
python -B live/panel_read.py ../vision-ab/ocr live/new-panel.json 2 quadD4 quadDhold4 quadD1
python -B live/panel_check.py live/new-panel.json
```

Repeat with 1 instead of 2 and a fresh filename. Recognition reads only the middle third of the tracked carton panel ROI. No ID list or truth enters recognition. The checker separately uses withheld truth and adds measured per-frame OCR cost to logged observation arrivals with a single FIFO worker. Require two adjacent matching reads above or equal to 0.95, a continuing track and 250 ms freshness. Test stale, duplicate, changed track and held replacement. Use the original class-only speech start times as deadlines.

Both trials matched 58/58 eligible crops from two repeated synthetic carton passes. 54 frames passed the two-read check. No carton ID was returned on the crossing. The one-thread trial missed the held replacement deadline (2/3 ready). The two-thread trial reached 3/3 with median 79.4 ms per crop and maximum 144.0 ms. See panel-results.json (one) and panel-two.json (two). These correlated observations measure two labels. CPU contention during live simulation, acoustic output and the duration of a spoken ID remain untested here. This offline tool never changes the class-only speech path.
