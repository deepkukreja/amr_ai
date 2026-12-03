# Change camera bitrate while streaming

The previous [variable-link test](camera-adaptive-link.md) preserved the focused feed while restarting the auxiliary publisher, with about 2.7–2.8 seconds to show a frame at the new quality. This trial reuses the same camera bench, bandwidth schedule and policy. It changes the auxiliary encoder's bitrate while keeping its video dimensions, frame rate and connections constant.

The auxiliary source is a live GStreamer test pattern. It sends 640 × 360 H.264 at 15 fps using `x264enc`. GStreamer marks the encoder's `bitrate` property as mutable while playing and applies reconfiguration when encoding. A single FFmpeg process packetizes the encoded stream into RTSP with `-c:v copy`. The relay forwards MediaMTX WebRTC traffic to the actual browser panel. The focused feed continues to use the existing FFmpeg fixture. [GStreamer x264enc documentation](https://gstreamer.freedesktop.org/documentation/x264/index.html) · [GStreamer runtime reconfiguration source](https://github.com/GStreamer/gstreamer/blob/1.24.2/subprojects/gst-plugins-ugly/ext/x264/gstx264enc.c)

At each quality change the benchmark checks the live encoder process identity and measures encoded bytes after a 1.5 s settling period. It also checks that the gateway accepted each RTSP publisher once, that each browser pane kept its original stream, and that frames continued without an interruption alert. Acknowledging the bitrate command only verifies the property. The raw encoded bytes verify the change in output. Frame cadence measures browser presentation and leaves capture-to-display latency for a separate test.

## Results

Two passes with GStreamer 1.24.2 and x264 under Ubuntu 24.04 WSL sent the auxiliary video into FFmpeg 8.1.2, MediaMTX 1.21.3 and Edge 158 on Windows. Four front- and rear-focused runs each applied three bitrate changes across a 700 → 420 → 700 kb/s video budget with a brief recovery in between. The encoder kept a single process per run, each RTSP path published once, and both browser panes kept the same stream throughout.

| Metric | Observed |
| --- | ---: |
| Initial full auxiliary output (260 kb/s target) | 231–239 kb/s |
| Reduced auxiliary output (60 kb/s target) | 40–45 kb/s |
| Restored auxiliary output (260 kb/s target) | 245–254 kb/s |
| Focused presentation rate during weak-link phases | 14.5–15.5 fps |
| Auxiliary presentation rate during weak-link phases | 12.5–14.2 fps |
| Largest within-phase presentation gap on either feed | 183 ms |
| Interruption alerts or relay queue drops | 0 |

Use in-place bitrate changes for the next bench increment. This trial preserved frame dimensions and nominal cadence while lowering the encoded rate. The reduced bitrate can also reduce image detail. Assess visibility on representative recordings and the eventual camera. The test pipes encoded bytes from WSL into a Windows remuxer and regenerates presentation timestamps for the 15 fps fixture. Field testing needs the real capture clock, an independent estimate of available bandwidth, and real telemetry traffic on the shared link.

## Run locally

Use the [shared link prerequisites](camera-shared-link.md#reproduce) and a Linux GStreamer environment with `python3-gi`, the GStreamer typelib, base plug-ins and the x264 plug-in from the Ugly plug-ins package. The bench launches `python3` on the host by default. Set `RBW_GST_FIXTURE_COMMAND` to a JSON array containing the command and its fixed arguments if the encoder runs under WSL. The command must run [camera-gstreamer.py](../benchmarks/camera-gstreamer.py), forward stdin, and leave stdout for binary H.264.

```sh
node benchmarks/camera-shared-link.mjs --in-place
```

The test opens isolated loopback ports and tries front and rear focus in separate runs. It keeps the previous modeled 120 kb/s allowance for telemetry. Actual telemetry traffic, bandwidth estimation and a physical encoder remain separate qualification tasks.

The [receiver-feedback bench](camera-receiver-feedback.md) adds acknowledged telemetry traffic and a separate check of reduced-rate image detail on recorded footage.
