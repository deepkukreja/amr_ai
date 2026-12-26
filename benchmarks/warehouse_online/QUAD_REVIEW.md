# Four-camera speech review

**Pass for the three D runs with silent output.** This applies to a single moving rig in Gazebo, a 480 × 270 front RGB-D image, three 320 × 192 RGB views and a 721-ray scan. All four cameras were rendered, received and hashed. Only the front view supplied model crops. The other three are RGB only. No simultaneous four-view model or four-depth-camera performance, audible playback, navigation, OCR or Jetson claim follows.

[Producer and speech implementation](https://github.com/deepkukreja/amr_ai/tree/ce111519e8c273816a46afbd8353a5b027b1dc23/benchmarks/warehouse_online/live) and [independent evidence](review-quad.json) are on separate branches. The owner ran the live model. This independent review reran tracking and verified model inputs and recorded predictions offline. It did not generate new predictions.

## Final observations

| Run | Fixture | Word | Qwen ms | Start ms | Finish ms | Finish from first presence ms | Confirmation after finish ms |
|---|---|---|---:|---:|---:|---:|---:|
| quadD4 | HD47 | Box | 545 | 636 | 1147 | 1274 | 87 |
| quadD4 | MX82 | Box | 265 | 340 | 851 | 1189 | 61 |
| quadD1 | crossing | Obstruction | 511 | 580 | 1265 | 1375 | 71 |
| quadDhold4 | MX82 | Box | 222 | 397 | 908 | 1239 | 95 |

Start and finish use the earliest Windows heartbeat bound of the triggering six-channel sample. Qwen and synthesis overlap. First presence means the earliest sampled pose overlapping the corridor. Median first-presence onset was 710 ms and median finish 1257 ms. The next observation after completion is a sampled confirmation, not a measurement of remaining time before disappearance. The null sink cannot establish acoustic timing or word intelligibility.

Qwen predicted crate for the crossing. Four consecutive single-surface observations with LiDAR and depth support justified a generic warning only. The two carton sequences each withheld one additional conflicting prediction. In the delayed control, HD47 was withheld across clearance and replacement, then MX82 completed once. IDs were derived from poses. Zero motion requests were recorded.

Across 105 sets at 10 Hz simulation time (8.59–9.00 Hz host cadence), 113 audio blocks completed with the same tracked identity. Peak frame age was 108.851 ms. All 102 consecutive intervals passed the 250 ms continuity check. Model startup, earlier simulator render time and audio device latency are outside the timing window.

## Development controls

- A4 had 28 of 34 intervals above 250 ms and one distinct rear image. Both carton announcements were lost. Repeated pixels alone do not diagnose the sensor.
- B4 had no deadline gaps but its first carton changed track by the confirming sample. B1 stayed silent on disagreement. Bhold4 passed separately.
- C1 passed with generic wording. C4 and Chold4 interrupted after six and 23 blocks respectively, with 16 and seven deadline gaps. The earlier 640 × 360 configuration is not cleared for repeatable timing.
- D used fewer pixels and faster file synthesis relative to B. The runs differ in load, scene details and configuration. They cannot isolate one cause or establish a general success rate.

## Repeat offline

Use the [single-camera verification environment](INDEPENDENT_FINISH.md). Point LIVE_CAPTURE_DIR at the retained live directory containing the run folders and the owner's quad-results.json. Run from benchmarks/warehouse_online in Linux.

```bash
set -eo pipefail
python3 -B independent_finish.py "$LIVE_CAPTURE_DIR" quadA4 quadB4 quadB1 quadBhold4 quadC4 quadC1 quadChold4 quadD4 quadD1 quadDhold4 | cmp review-quad.json -
python3 -B independent_finish.py "$LIVE_CAPTURE_DIR" | cmp independent-finish.json -
```

The verifier reads dimensions and field of view from each SDF, checks source stamps and hashes, replays the frozen detector and tracker, verifies the model crop, and reconstructs identity from both moving bodies' lateral extents. It checks the PCM byte count and silence trim, serializes block durations from actual write times, and takes the later of that finish and the reported end. The track and pose must persist through the next sample. Receipt timestamps use only the host clock. A continuity gap is the previous sample's earliest bound to the following row's availability. No fixed Windows–Linux clock offset is assumed.

Negative checks reject missing, mistimed and incorrectly bounded camera sets, missing confirmation, a substituted object and an extended crossing. Earlier failures are included in the aggregate. A passing D set requires all expected messages, sustained tracks, a silent held replacement, distinct changing auxiliary images and no deadline gaps.
