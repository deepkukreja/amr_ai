# Automatic auxiliary quality on a shared camera link

This benchmark exercises a two-level controller against the recorded footage used in the [fixed-rate comparison](camera-recorded-link.md). The focused camera publishes the existing full-rate H.264 recording. The secondary camera runs one live x264 encoder and switches between 150 kb/s with a full-rate source and 60 kb/s with the smaller, slower source profile. Both settings use a 640 × 360 H.264 stream. The browser uses the normal receive-only camera view against the isolated MediaMTX fixture.

## What drives a change

The benchmark routes both camera sessions through the same shaped link. The packet scheduler serves state telemetry first, the focused camera second, and auxiliary video and test traffic third. A packet already in service finishes first. The browser's selected ICE routes are checked against the two relay listeners. Each run sets one fixed focus direction.

Small heartbeat probes confirm continued receiver feedback. During admission, one extra 688-byte packet joins the auxiliary queue per 50 ms tick. The controller monitors measured packet drops at the managed egress and acknowledgements of the offered load. Queue wait time is logged for diagnosis. Short packet-pair spacings overlapped at 420 and 540 kb/s on this Windows host. Round-trip and queue-wait spikes also interrupted some 540 kb/s trials with zero packet drops. [RFC 5136 on link capacity and usage](https://www.rfc-editor.org/rfc/rfc5136)

The fixture starts at 60 kb/s. After 1.5 seconds without a congestion signal, it offers the extra traffic for up to 2.4 seconds. It replaces that traffic with the 150 kb/s setting once at least 32 test packets have been acknowledged without triggering fallback. Four drops within 300 ms or a heartbeat gap longer than 350 ms return the encoder to 60 kb/s and defer another test for 12 seconds. The test trace starts at 540 kb/s, drops to 420 kb/s, returns to 540 kb/s for 1.5 seconds, drops back, then recovers to 540 kb/s. The configured service rate stays in the shaper. Applying this approach in the field requires access to a relevant managed queue or a separately validated network signal.

## Bench results

Four runs used both focus directions on the THUD++ aisle and JAAD 0004 pair, and on the THUD++ turn and JAAD 0001 pair. Each run raised the auxiliary target once during warm-up, lowered it at the first bandwidth drop, stayed at 60 kb/s through the brief rebound and second weak phase, and raised it again during sustained recovery.

| Check | Measured result |
| --- | ---: |
| 540 → 420 kb/s drop to acknowledged 60 kb/s setting | 593–1,018 ms |
| Sustained return to 540 kb/s to acknowledged 150 kb/s setting | 3.98–5.06 s |
| Focused video during the first 420 kb/s window | 14.3–15.0 displayed fps |
| Longest focused presentation gap across all phases | 177 ms |
| Auxiliary video during the first 420 kb/s window | 4.6–7.1 displayed fps |
| Longest auxiliary presentation gap across all phases | 700 ms |

Both RTSP publishers and both browser streams retained their identities in every run, with zero interruption alerts. Queue drops ranged from 83 to 673 in the first weak window. The receiver acknowledged all 2,269 generated state packets, with 106–107 ms p95 delivery during that window. The result establishes continuity for the focused stream on this trace. In the same interval the auxiliary view updates slowly, and the earlier image-detail test limits the 60 kb/s setting to evaluation as an overview. Operator recognition and field-link behavior remain to be tested.

## Reproduce

Use the [recorded preview diagnostic](camera-recorded-preview.md#reproduce) to prepare the two camera inputs and the [in-place encoder prerequisites](camera-inplace-bitrate.md#run-locally). For each result directory, export its normalized lossless reference as packed I420. The GStreamer fixture repeats those frames with an increasing playback clock across loops. It uses one software encoder throughout the run. The Windows RTSP remuxer regenerates presentation timestamps at the fixed cadence. [GStreamer appsrc](https://gstreamer.freedesktop.org/documentation/app/appsrc.html)

```sh
ffmpeg -i front-results/reference.mkv -map 0:v:0 -pix_fmt yuv420p -f rawvideo front.i420
ffmpeg -i rear-results/reference.mkv -map 0:v:0 -pix_fmt yuv420p -f rawvideo rear.i420
node benchmarks/camera-shared-link.mjs --recorded-capacity front-results rear-results /path/to/front.i420 /path/to/rear.i420
```

Pass raw file paths as seen by the GStreamer process. For GStreamer under WSL, use Linux paths. The runner records acknowledged encoder changes, the observed profile, test-load acknowledgements, packet drops, presentation gaps, session counts and telemetry delivery. Browser frame counts measure presentations. The 60 kb/s configuration can include held source images.

The [focus handoff benchmark](camera-focus-handoff.md) moves priority and encoder budgets between the two cameras on an existing connection.
