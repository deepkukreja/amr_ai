# Recorded cameras on the shared link

This run feeds the exact H.264 files from the [recorded preview comparison](camera-recorded-preview.md) through the real receiver panel. FFmpeg loops each file in real time and copies its encoded video into RTSP. MediaMTX serves both paths over WebRTC. The Edge receiver and generated state telemetry share the same shaped loopback link. State telemetry is served ahead of waiting video packets. Video feedback probes share the camera traffic class.

## What the benchmark measures

Both directions take a turn as the focused feed. Each focused path uses the full 260 kb/s target. The auxiliary path uses either full-detail 150 kb/s at 15 new frames per second or the 60 kb/s preview at 7.5 source updates per second. Both files decode at 640 × 360 and 15 fps. Rate settings stay fixed within each run. The test compares each preset's headroom and covers a 820 → 540 → 420 kb/s bandwidth sequence, a complete three-second outage, and recovery at 820 kb/s. The shaper adds 65 ms each way.

The receiver hashes each H.264 picture slice before decoding and associates that hash with the presentation callback using the RTP timestamp. Each published picture is indexed from the file's checked timing map. The calculation identifies display slots that carry a new source sample and slots that intentionally hold the preceding sample. Ambiguous or absent matches are counted as unknown. The watcher passes through the original encoded bytes. A matched new source sample is an observation about the recording timeline. Measuring capture-to-display delay requires separate capture timing from the robot. [WebRTC encoded transforms](https://www.w3.org/TR/webrtc-encoded-transform/)

## Results

Eight runs used two pairs of recordings from the previous benchmark. The first paired the THUD++ aisle with JAAD 0004. The second paired the THUD++ turn with JAAD 0001. Each pair ran both focus directions and both auxiliary presets. The browser attributed 4,910 of 4,914 presentations to known source samples. Each bandwidth window lasted about 6.5 seconds. Rates below are the ranges across the four runs for each setting.

| Shared link | Auxiliary target | Focused displayed fps | Auxiliary new samples/s | Relay drops per window |
| --- | ---: | ---: | ---: | ---: |
| 540 kb/s | 60 kb/s | 14.1–14.9 | 6.6–7.4 | 0 |
| 540 kb/s | 150 kb/s | 13.4–15.1 | 14.0–14.8 | 0 |
| 420 kb/s | 60 kb/s | 14.6–14.8 | 6.9–7.4 | 0 |
| 420 kb/s | 150 kb/s | 3.1–3.8 | 3.5–8.3 | 202–521 |

At 540 kb/s, the 150 kb/s preset used 466–487 kb/s across the shared link and neither camera showed an interruption. At 420 kb/s, the focused camera entered the interrupted state in every 150 kb/s run, with gaps of up to 3.75 seconds. The auxiliary camera showed interrupts in three of those runs, with a longest gap of 4.92 seconds. At the same link rate the 60 kb/s preview displayed about 14 fps, with roughly half of the displayed images carried forward from an earlier sample. Priority state telemetry acknowledged 3,303 of 3,306 packets offered outside the deliberate outage, with 104–110 ms p95 delivery in the 420 kb/s phase.

Both feeds presented zero frames in the final second of the deliberate outage in all eight runs. In the second set the panel was checked directly and showed interrupted on both feeds at the end of the outage. First attributed new frames after restoration arrived in 1.19–3.33 seconds. Each camera kept its RTSP publisher through the full trace.

Keep the 150 kb/s auxiliary preset available when the link has enough measured headroom. The 420 kb/s trial supports reducing or dropping auxiliary traffic promptly to protect the focused feed. Treat the 60 kb/s preset as an overview candidate because the recorded image comparison found cases where people were difficult to distinguish. An operator recognition trial and live-link validation are needed to set deployment thresholds.

The [automatic quality benchmark](camera-capacity-link.md) exercises in-place fallback and admission on these recordings using the managed egress queue.

## Reproduce

Run the [recorded preview diagnostic](camera-recorded-preview.md#reproduce) for each input, then pass the two result directories to the [shared-link bench](camera-shared-link.md#reproduce).

```sh
node benchmarks/camera-shared-link.mjs --recorded-link /path/to/front-results /path/to/rear-results
```

The console and media gateway bind isolated loopback ports while the normal dashboard preview can stay open. The runner prints results as JSON, including the actual rates of the replay files, relay drops, telemetry delivery, displayed cadence, attributed source samples, and recovery time to the first matched new sample.
