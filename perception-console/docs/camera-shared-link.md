# Front and rear video on a shared link

This test uses two standalone FFmpeg encoders, the local MediaMTX gateway and the actual **Camera bench** page. The earlier [camera-link benchmark](camera-link-benchmark.md) used browser senders and four views. Here the source budget is configured on the encoders, as it would be for a camera pipeline on the robot.

| Profile | Front encoder | Rear encoder | Shared video link |
| --- | --- | --- | --- |
| Unshaped | 640 × 360, 15 fps, 260 kb/s | 640 × 360, 15 fps, 260 kb/s | Uncapped |
| Two full feeds | Same | Same | 420 kb/s |
| Front focused | Same | 320 × 180, 7 fps, 85 kb/s | 420 kb/s |
| Rear focused | 320 × 180, 7 fps, 85 kb/s | 640 × 360, 15 fps, 260 kb/s | 420 kb/s |

The relay carries encrypted UDP from both WebRTC sessions. The test verifies that the browser selects the relay for both feeds. The constrained profiles add 65 ms delay each way and serialize gateway-to-browser datagrams against one 420 kb/s budget, including 28 bytes of UDP and IPv4 overhead per packet. A packet is dropped if its estimated time to leave the shared queue would exceed 150 ms, before propagation delay. The return path has propagation delay. Random loss and additional traffic are absent.

Both feeds connect before shaping begins. Each profile waits two seconds after configuring the link and then measures eight seconds. The runner records offered and forwarded rates and packet drops at the relay, actual browser frame presentations, longest gap between presentations, and transitions to **Feed interrupted**. The gap calculation includes the edges of the observation window. This test configures the encoder budgets before each connection. The focus control in the product changes layout.

## Results

Two passes on Windows used FFmpeg 8.1.2, MediaMTX 1.21.3 and Edge 158. The rates below include UDP and IPv4 overhead measured at the relay. Frames per second count video presented by the browser.

| Profile | Forwarded (kb/s) | Front fps | Rear fps | Longest front gap | Longest rear gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unshaped | 565–566 | 15.0–15.1 | 15.0 | 102–133 ms | 100–133 ms |
| Two full feeds | 321–377 | 2.4 | 0–0.6 | 3.72–4.55 s | 4.63–8.01 s |
| Front focused | 381–385 | 14.7 | 5.2–5.4 | 133–167 ms | 467–500 ms |
| Rear focused | 383–395 | 6.7–7.0 | 11.9–12.0 | 199–533 ms | 301–367 ms |

Both full-rate feeds showed interruptions in both passes. The shared queue dropped roughly 61–68% of the datagrams offered in that profile. Across the four focused windows, the queue dropped about 2–4% and neither feed entered **Feed interrupted**. Focused profiles still showed uneven cadence, especially on the auxiliary feed. The largest focused-side gap was 367 ms. A receive-state label and an average bitrate leave those gaps invisible.

Use a smaller auxiliary feed and reserve bandwidth for packet bursts and other robot traffic. Step encoder quality down before repeated stalls, then test how quickly it can step up without another interruption. The current experiment measures presentation under a fixed queue and delay with short generated clips. It leaves automatic switching, capture-to-display latency, visibility of hazards, competing telemetry and live network performance to separate checks.

The [variable-link benchmark](camera-adaptive-link.md) tests automatic auxiliary encoder changes and records what the focused and secondary feeds display during the switch.

## Reproduce

Use the same FFmpeg, MediaMTX and Playwright setup as the [camera gateway check](live-camera-bringup.md#run-the-loopback-transport-check). From `perception-console`, run `node benchmarks/camera-shared-link.mjs`. The runner starts its own loopback console on TCP 4198, gateway on TCP 19554 and 19889 and UDP 19189, and creates ephemeral UDP relay sockets. It prints one JSON result and closes its processes and sockets. The regular preview can stay open.
