# Camera adaptation from receiver feedback

This bench compares two questions. Can the receiving side detect congestion while telemetry and both videos share one link? Does the reduced video rate still retain useful scene detail? The link trial uses the existing [in-place H.264 encoder](camera-inplace-bitrate.md). The image trial uses two public THUD++ Store Capture 2 excerpts from the local RGB-D replay. [THUD++ paper](https://arxiv.org/html/2412.08096)

## Shared video and telemetry test

The fixture puts two WebRTC feeds and UDP state packets in the same forward queue. The generated state packets carry 600 bytes each and the timer requests one every 50 ms. A loopback receiver acknowledges each delivered packet. The return path adds 65 ms of propagation delay, and the forward path adds the same propagation delay plus serialization and queueing. The total shared link moves between 820 and 540 kb/s. Telemetry consumes actual queue capacity during this run.

The sender-side policy receives acknowledgement times and round-trip delay from that receiver. Its inputs contain no configured link rate. Three consecutive acknowledgements more than 65 ms above the measured round-trip floor, or 450 ms without a valid acknowledgement, select 60 kb/s. After congestion, a 12-second cooldown and at least three seconds without an elevated acknowledgement allow a 150 kb/s probe. A further 1.5 seconds of healthy feedback allows 260 kb/s. The trial uses a fixed propagation path. Changes to the propagation floor, longer weak periods, and cross-traffic patterns need separate tests.

Run `node benchmarks/camera-shared-link.mjs --feedback` with the [in-place setup](camera-inplace-bitrate.md#run-locally). Each run focuses front or rear and varies the secondary encoder bitrate. The runner measures frame presentation and independent per-feed sessions, encoded auxiliary bytes, time to lower or raise bitrate, and telemetry delivery and acknowledgements.

### Results

Three passes tested both focus directions using the Windows/WSL fixture. The first sharp drop triggered the 60 kb/s setting after 637–972 ms. All six runs stayed reduced through the brief recovery and restored 260 kb/s after 4.09–5.36 seconds of sustained recovery, including the probe. The final pass measured 42–43 kb/s of actual auxiliary video during the second weak window. The RTSP publishers stayed connected across all rate changes.

The focused browser session stayed connected in five of six runs. On the first bandwidth drop it presented 4.0–14.4 fps, and one front-focused run reopened its browser stream after a presentation gap of about 2.6 seconds. During the second weak window, with video already reduced, the focused rate was 13.8–15.1 fps. The test delivered and acknowledged 2,790 of 2,803 state packets. Offered telemetry was 83–92 kb/s, with first-drop P95 delivery of 173–218 ms across runs.

Feedback can recover the stream after congestion. The observed slowdown and reconnect on a sharp drop make this policy a bench result. Use a reduced auxiliary profile when headroom is uncertain. Before operator use, test earlier reduction, prioritization for state traffic and a live auxiliary raster or cadence change under harder conditions.

## Recorded image detail

Two eight-second indoor excerpts used replay frame indices 30–149 and 178–297. The JPEG-decoded 640 × 360 frames were the reference. FFmpeg encoded baseline H.264 with the ultrafast preset, zero-latency tuning, a roughly one-second keyframe interval and a VBV buffer near 150 ms. Full-size profiles use 15 fps. The small profile uses every second input frame at 320 × 180 and 7.5 fps. For SSIM, it was upscaled to the reference dimensions and all profiles were scored against the same 60 even-indexed frames per excerpt. The table shows mean frame SSIM, where larger values indicate greater similarity to the recorded image.

| Encoder target and raster | Actual video rate | Aisle mean SSIM | Turn mean SSIM |
| --- | ---: | ---: | ---: |
| 60 kb/s, 640 × 360 at 15 fps | 34–42 kb/s | 0.421 | 0.454 |
| 60 kb/s, 320 × 180 at 7.5 fps | 39–40 kb/s | 0.529 | 0.558 |
| 150 kb/s, 640 × 360 at 15 fps | 134–136 kb/s | 0.550 | 0.578 |
| 260 kb/s, 640 × 360 at 15 fps | 234–239 kb/s | 0.666 | 0.679 |

At 60 kb/s and full raster, the decoded aisle frame at 4 seconds was flat gray. Every luma value in that frame was 128. The smaller profile retained large shelf shapes at that moment, with coarse edges and less frequent updates. Treat a smaller, slower preview as the next candidate for the secondary feed under severe pressure. The comparison measures image similarity on two indoor clips. Operator recognition and the continuity of switching raster or frame rate live still need direct checks.

The [live preview and telemetry-priority experiment](camera-preview-priority.md) tests switching to smaller source samples while keeping the encoded stream open, and compares FIFO with priority service for telemetry.
