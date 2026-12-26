# Warehouse perception and speech at recorded cadence

## Interruptible silent playback

The current online path uses short class phrases and paced output. [Playback checks](PLAYBACK.md) describe verification and limits. The following full-sentence baseline and commands refer to commit 76c5f0c. Preserve those folders for the paired test.

Simulation replay only. Read [aggregate replies](online-results.json) and [virtual cutoff results](cutoff-results.json). No speaker, dashboard delivery, robot motion or concurrent simulator and model test. The separate Fleet reader at e94c934 needs a validated observation field before it can consume these tracks.

## Evidence

Five Gazebo sequences each have 31 synchronized RGB, depth and LiDAR triples from 1 to 4 seconds at 10 Hz. The scenes cover an empty aisle, crossing, offset carton, crate and same-class replacement. The producer uses co-located simulated sensors. Hold truth out until audit. The printed IDs HD47 and MX82 are scoring metadata. Speech uses only a class.

| Run | Detector | Median / max frame age (ms) | Above 250 ms | Null submissions |
|---|---|---|---|---|
| trialA | det | 106 / 178 | 0 | 3 |
| trialFast | det/fast | 66 / 313 | 4 | 5 |
| trialSwap | det/fast with a held reply | 62 / 116 | 0 | 4 |

The single-read candidate hashes and decodes the same bytes. All three runs recorded 109/109 occupied and zero false presences in 46 clear frames. Class matches were 57/61 cartons, 27/31 crates and 17/17 unfamiliar. These are correlated frames and detector scores, not independent Qwen classifications. Ten track lifetimes include fragmentation. Host load varied. No guaranteed 100 ms deadline.

The Windows monotonic schedule starts before the WSL request for each raw frame. Frame age includes file I/O, perception and IPC. The warm Qwen 3.5 2B Q4_K_M query uses a 224 px crop and detector hint. The first continued observation of an eligible track triggers classification while tracking continues. Disagreement suppresses delivery. Output delay starts at the triggering frame deadline and ends at the silent sink check after fresh synthesis. It excludes model startup and acoustic playback. trialFast accepted delays ranged from 459 to 982 ms. The forced hold in trialSwap released the old reply at or after source-equivalent 2.8 s across a clear frame at 2.5 s. It was suppressed and the new carton accepted once.

The audit checks hashes, timestamps, latest measured track and truth at dispatch, WAV and PCM bytes and duplicate rejection. Its duration check projects the sentence onto the remaining truth interval. A separate virtual player uses logged observation ages and a 20 ms chunk boundary. In trialFast it would interrupt the first carton at 820 ms of 2199 ms. Only one of twelve submissions finished in the virtual player. End of capture can cause expiry and track fragmentation can cut off a correct description. No measured acoustic interruption. Keep continuous speech gated pending sustained tracks, shorter phrases and real cancellation tests.

## Repeat

Use the [parent environment](../warehouse_refresh/PROCEDURE.md) with sibling warehouse benchmarks present, Ollama on Windows, Microsoft Zira, Python with NumPy and OpenCV, and a WSL Python with NumPy and OpenCV. Run from this folder. Keep inputs and outputs local in a disposable copy. For a new isolated simulation, use Jazzy and Harmonic with the guarded workspace under ~/rbot-guarded/src containing small_warehouse.sdf. Reserve the simulator first. In WSL run the following in a fresh layout.

```bash
source /opt/ros/jazzy/setup.bash
(cd sim && python3 capture.py && python3 verify.py)
(cd det && python3 -B -m unittest test_track)
(cd det/fast && python3 -B -m unittest test_track)
```

For the original replay use the retained manifest, scenes, depth, lidar and truth files instead. The manifest digest is in the aggregate. In Windows PowerShell set WSL_PYTHON to the absolute Linux interpreter path and run sequentially with unused output names. These tests unload the model on exit. The audit commands write aggregates in the working directory.

```powershell
python -B online.py . det trialA
python -B online.py . det/fast trialFast
python -B online.py . det/fast trialSwap --delay-swap
python -B audit.py trialA trialFast trialSwap
python -B cutoff.py trialA trialFast trialSwap
```

Require the held_from and held_until fields and check the new acceptance separately. A missed trigger is inconclusive. Retain timing outliers. Do not run Python with assertions disabled.
