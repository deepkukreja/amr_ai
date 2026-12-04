# Camera focus transfer on a constrained link

This bench switches focus between the front and rear recordings while both RTSP publishers and browser sessions are connected. It uses the existing focus buttons in the receive-only camera panel. The bench maps that selection to the managed relay and encoders. The normal dashboard focus control changes the view layout.

## Transfer behavior

The shared queue serves state telemetry first, followed by the focused camera, then auxiliary video and probes. Each camera keeps its own transport route. On a transfer the relay reclassifies packets already waiting without changing either route or interrupting the current packet in service. It retains packet order within each camera flow. The old focused encoder acknowledges the 60 kb/s setting before the newly selected encoder is told to raise to 260 kb/s. Both paths keep the 640 × 360 H.264 format throughout the transfer.

The GStreamer fixture tags each I420 input frame with its original playback timestamp, records it at the encoder input, and associates it with the encoded H.264 picture. The browser joins the original sample to the presentation using a picture hash and RTP timestamp. The report distinguishes advancing, held, older and unattributed source samples. The handoff time includes the wait for five advancing source samples from the new encoder setting within a 400 ms display window. It uses browser time from the click request. Measuring physical capture age requires a synchronized capture clock. [GStreamer buffer reference timestamps](https://gstreamer.freedesktop.org/documentation/gstreamer/gstbuffer.html#gst_buffer_add_reference_timestamp_meta) · [WebRTC encoded transforms](https://www.w3.org/TR/webrtc-encoded-transform/)

## Loopback results

Four runs started in both directions on the THUD++ aisle and JAAD 0004 pair and on the THUD++ turn and JAAD 0001 pair. Each run switched away and back, giving eight handoffs. Both publishers, encoder processes, and browser stream identities persisted across every handoff. Neither panel registered an interruption alert during the measured transfers.

| Check | Measured result |
| --- | ---: |
| Click request to moved queue priority | 21–97 ms |
| Click request to acknowledged reduction of the old feed | 124–202 ms |
| Click request to acknowledged raise of the newly focused feed | 231–311 ms |
| Click request to five verified advancing samples | 727–885 ms |
| Longest focused presentation gap during the transfer windows | 302 ms |
| Longest auxiliary presentation gap during the transfer windows | 467 ms |
| State telemetry acknowledged | 863 of 863 packets |

From one second after the new encoder acknowledged its higher setting, the focused stream showed 13.6–15.2 advancing source samples per second and the auxiliary stream showed 6.0–7.4. Fourteen auxiliary presentations could not be attributed to a source sample. The link, encoders, and source clocks were controlled by the bench. A field trial must also verify real capture age and recognition of people and obstacles during the handoff.

## Reproduce

Use the [recorded capacity benchmark setup](camera-capacity-link.md#reproduce) and supply two 640 × 360 packed I420 recordings at 15 fps. Pass paths as seen by the GStreamer process, which uses Linux paths when launched under WSL. The benchmark runs with both initial focus directions at a shared 420 kb/s and 65 ms delay each way. Each run switches away and back while sending priority state telemetry.

```sh
node benchmarks/camera-shared-link.mjs --focus-handoff /path/to/front.i420 /path/to/rear.i420
```

The JSON result includes encoder acknowledgements, the time to the advancing frame batch, publisher and stream continuity, presentation gaps, original source update counts, and state telemetry delivery. The bench uses local isolated ports.
