# Moving-object speech acceptance

**Pass for the three recorded live simulation trials with a silent sink.** Four messages started and four completed while the same object and track were still supported. Three more attempts emitted zero blocks, including the first carton deliberately held until its replacement and two detector/model disagreements. The messages were single class words. HD47 and MX82 are fixture names derived from poses, not recognized or spoken IDs.

Use [the live implementation](https://github.com/deepkukreja/amr_ai/tree/64bfdeb54fbaeaf628bc09c6baabf580f81d1cce/benchmarks/warehouse_online/live) to inspect the producer and consumer. That branch starts from 76c5f0c and implements its own paced writer. The separate 9663faa playback implementation did not generate these receipts. [Independent results](independent-finish.json) pin both receipt and pose hashes.

| Trial | Object | Time to first block | Calculated finish | Same track confirmed after finish |
|---|---|---:|---:|---:|
| joined4 | HD47 | 639 ms | 1330 ms | 28 ms |
| joined4 | MX82 | 304 ms | 995 ms | 106 ms |
| joined1 | Crossing obstruction | 647 ms | 1613 ms | 43 ms |
| joinedhold4 | MX82 | 444 ms | 1135 ms | 107 ms |

Times start at the Windows heartbeat bound for the triggering continued observation. That heartbeat was already available at the final sensor callback. It does not time Gazebo rendering or model startup. Each PCM block begins no earlier than its write time or the previous block's calculated finish, whichever is later. Use the later of the resulting finish and the logged end. This accounts for serialization without assuming a physical device latency. The last column measures the next confirming sample, not the time to disappearance.

## Independent replay

From this directory in Linux or WSL with NumPy, OpenCV and psutil, run the following with the retained local folder containing joined4, joined1 and joinedhold4. Keep captures private. Use matching OpenCV PNG encoding for crop hash comparison.

```bash
python3 -B independent_finish.py "$LIVE_CAPTURE_DIR" > /tmp/warehouse-finish-check.json
cmp independent-finish.json /tmp/warehouse-finish-check.json
```

The verifier recomputes the frozen detector and tracker from 315 hashed files, checks all seven model input crop hashes and uses recorded model predictions. It independently derives the occupant from each moving body's lateral extent and rig pose rather than a scheduled switch. It checks 154 block receipts, WAV hashes, silence trimming, source freshness, class, track, and a matching sample at or after the serialized end. Nine negative checks reject missing trailing evidence, a substituted identity at confirmation and a crossing extended by 200 ms. No new model inference, simulator launch, audio device or control interfaces are required.

This is one moving RGB-D and LiDAR rig sampled at 10 Hz simulation time. No guarantee between samples, acoustic timing, four-camera contention, target board performance or production readiness follows. Earlier exploratory runs are outside the three-trial result, including pulse4 with an interrupted message and hold4 without sufficient trailing evidence. No general success rate can be estimated from these trials.
