# Live auxiliary preview and telemetry priority

The auxiliary camera fixture now has two source paths through the same encoder. The full path samples 640 × 360 at 15 fps. At the 60 kb/s setting the other path samples 320 × 180 at 7.5 fps. That path scales the samples back to 640 × 360 and duplicates at most across short source intervals to match the same nominal 15 fps transport format. An input selector changes paths while the publisher is running. The benchmark reads the low path's negotiated dimensions, cadence, sample counter and selected mode. The browser's decoded dimensions and stream identity are checked separately. [GStreamer input selector](https://gstreamer.freedesktop.org/documentation/coreelements/input-selector.html) · [GStreamer video rate conversion](https://gstreamer.freedesktop.org/documentation/videorate/index.html)

Keeping a fixed encoded format lets this trial avoid negotiating a new raster with the browser. The preview carries fewer new source frames. The remuxer assigns presentation timestamps to the raw stream, and the browser counts repeated frames when it displays them. Real overlays and capture freshness need preserved acquisition timestamps. The source in this live test is generated. The [offline THUD++ comparison](camera-receiver-feedback.md#recorded-image-detail) measured detail at smaller encoded raster and cadence. Assess fixed-format preview detail and motion visibility with representative footage before using this profile for operator decisions.

## Shared queue and feedback

The loopback run compares arrival-order service (FIFO) with a queue that serves waiting state telemetry ahead of waiting video. A packet already being serialized finishes first. The two cases use the same 820 → 540 kb/s drop and later recovery, 65 ms added delay each way, and a 150 ms waiting limit. Both cameras and the generated telemetry share the same forward service rate. The priority queue keeps 16 waiting slots for telemetry and 112 for regular traffic.

An 84-byte probe joins the video class at each telemetry tick. The controller reads those acknowledgements with the existing round-trip rules. Protected state packets are measured independently. This prevents prompt telemetry delivery from masking a queue of waiting video. The fixture uses synthetic video and state payloads on one host. Traffic classification, actual telemetry and field latency need separate integration evidence.

## Loopback results

Two passes covered both focus directions for each queue, for eight runs through GStreamer, FFmpeg, MediaMTX and Edge 158. The ranges below are per-run measurements from the first 540 kb/s phase, which includes the transition from full quality.

| Measurement | FIFO | Telemetry priority |
| --- | ---: | ---: |
| 95th-percentile telemetry delivery time | 186–217 ms | 95–97 ms |
| 95th-percentile video-class probe delivery time | 186–217 ms | 174–204 ms |
| Focused video presentation rate | 10.7–14.1 fps | 13.4–13.7 fps |
| Auxiliary video presentation rate | 9.9–12.5 fps | 8.5–12.3 fps |
| Largest presentation gap across both feeds | 567 ms | 550 ms |

The controller reduced auxiliary quality within 541–869 ms with either discipline and returned to full quality during sustained recovery. The second weak phase produced about 7.49 new low-resolution samples per second and 13–22 kb/s of auxiliary H.264 on this generated scene. The browser continued to decode 640 × 360. Both RTSP publishers and both WebRTC streams kept their identities in all eight runs, with zero interruption alerts. The receiver acknowledged 3,621 of 3,622 generated state packets. Telemetry delay fell consistently with priority. Video performance varied by run and which camera had focus.

## Reproduce

Run `node benchmarks/camera-shared-link.mjs --preview-priority` using the [in-place setup](camera-inplace-bitrate.md#run-locally). It runs both scheduling disciplines for both focus directions and releases the isolated listeners at exit. The report includes each feed's displayed cadence, session count, selected sampling profile, measured auxiliary encoded rate, and telemetry and probe delivery.

The [recorded preview comparison](camera-recorded-preview.md) evaluates the fixed-format profile's image detail and held frames in moving indoor and outdoor footage.
