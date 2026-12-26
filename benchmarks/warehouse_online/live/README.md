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
