# Camera image updates

The live camera panel reports whether the browser is receiving video and whether the presented images are advancing at the source. This matters when an encoder keeps transmitting a held image. Frame delivery can look healthy while the image remains frozen.

| Panel state | Evidence |
| --- | --- |
| Image updating | The console matched advancing source sequences to displayed pictures. |
| Image held | The console continued to match displayed pictures to the same source sequence for at least 800 ms. The view covers the held image and reveals video again when the sequence advances. |
| Source updates unverified | Pictures are arriving and there is insufficient source evidence. Unmarked video and browsers without encoded transforms can still display video with this status. |
| Feed interrupted | Advancing browser presentation timestamps stopped. The existing receiver clears the feed and reconnects. |

The update indicator measures progress in the source sequence. A delayed stream can show advancing images. Capture age requires actual acquisition timestamps, a clock relationship with a measured error bound, and an end-to-end check against a physical timing target.

## Source contract

Source progress is opt-in per slot. Set `RBW_CAMERA_SOURCE_PROGRESS=1` for the front feed or `RBW_REAR_CAMERA_SOURCE_PROGRESS=1` for the rear feed when using a compatible H.264 publisher.

For this fixture, the GStreamer source attaches the original recording sequence before sampling. The encoder output carries it in a dedicated H.264 user-data-unregistered SEI NAL before the picture slices. The payload is the 16-byte UUID `c62aa989-f2bd-4fe7-ba10-6b2e36f24d81` followed by an unsigned 64-bit big-endian sample sequence in the JavaScript safe-integer range. Duplicate deliveries of the same source image keep the sequence. The sequence increases for new acquisitions and belongs to one publisher timeline per receive session. A publisher restart that resets the sequence should establish a new session.

On the receiver, a worker forwards the encoded picture to the decoder unchanged and reports the marker with its RTP timestamp. The console uses a per-receiver match with the actual video presentation callback. Duplicate, missing and out-of-order evidence cannot create a new image update. A gateway that strips the marker or transcodes without preserving it leaves source updates unverified. [GStreamer H.264 SEI support](https://gstreamer.freedesktop.org/documentation/codecparsers/gsth264parser.html) · [WebRTC encoded transforms](https://www.w3.org/TR/webrtc-encoded-transform/) · [Video presentation callbacks](https://wicg.github.io/video-rvfc/)

## Reproduce

Use the [recorded capacity benchmark setup](camera-capacity-link.md#reproduce), build the console and supply two packed 640 × 360 I420 recordings at 15 fps. Pass the paths as seen by GStreamer.

```sh
npm run build
node benchmarks/camera-shared-link.mjs --source-progress /path/to/front.i420 /path/to/rear.i420
```

The runner serves the production console build and its camera config, then plays the two feeds through RTSP, MediaMTX and WebRTC. It constrains the shared link to 420 kb/s with 65 ms of added delay each way, tests front focus on a desktop viewport and rear focus at 390 px, and changes the secondary source between advancing, held and advancing without a marker. The browser checks what is visible while also counting presentations, interruptions and session identities.

## Recorded bench results

Four runs used two indoor THUD++ and two outdoor JAAD excerpts, paired across both focus directions in Edge 158. Each mode change was measured from the fixture request to the matching console state.

| Secondary feed change | Measured time |
| --- | ---: |
| Source held to warning and cover | 1.41–1.45 s |
| Source resumed to visible updating image | 0.92–0.94 s |
| Markers removed to unverified status with video still visible | 1.43–1.93 s |
| Markers restored to updating status | 0.91–0.95 s |

Both feeds continued to present pictures during the hold, and the focused feed remained updating. The held feed presented 14–17 pictures during the measured 1.2-second window after the warning. Both browser streams and RTSP publishers kept their identities during the changes. The end-to-end times include fixture buffering, the media link and browser presentation. They apply to the local replay path.

## Decisions before wider use

1. Use the [operator comparison](teleoperator-camera-layout.md#operator-comparison) to rehearse reversing and doorway-crossing tasks. Use the [recorded pilot](camera-recognition.md) to compare the full and reduced H.264 settings. Compare misses, wrong identifications and time to a correct mark per task. Treat the 60 kb/s auxiliary view as an overview until the encoded-video trial shows what operators can recognize.
2. On the first hardware bench, qualify one camera end to end. Preserve the acquisition identity through its real encoder and gateway, measure age and loss recovery on the intended link, and verify that camera registration is accurate before placing LiDAR, map or detection overlays over the video.
3. Add side feeds where an empty or loaded chassis has a measured blind spot. Repeat recognition and latency checks for indoor and outdoor light transitions. Use the same directional controls across configurations.
