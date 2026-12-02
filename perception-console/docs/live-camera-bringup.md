# Live camera bring-up

Start with one front camera and a read-only operator on the same wired network. Keep the robot stationary until the stream, calibration and link interruption checks pass. The robot profile maps camera positions to feeds, so the same console can be used on different AMRs and at indoor or outdoor sites.

| What the operator needs | Data path |
| --- | --- |
| Continuous video | Camera or onboard encoder → RTSP over the robot's local network or loopback → MediaMTX → WebRTC video in the dashboard. |
| Map and overlays | Camera driver publishes ROS 2 `Image` and `CameraInfo`. The observer uses their acquisition stamps and optical TF alongside SLAM, LiDAR and Nav2 data. Use these inputs for calibrated overlays and retain image-only viewing when registration is unavailable. |

The existing console already shows a bounded JPEG preview and a calibrated path using the [ROS observer](ros-stream-plan.md#running-the-observer). That path is useful on the bench and for diagnostics. **Replay** uses recorded files and a timeline. Camera trial and its transport benchmarks use synthetic clips. The WebRTC gateway check below uses a standalone encoder and the gateway's browser player. Embedding this stream in the operator console is the next step.

## Connect the first camera

1. **On the AMR computer**, use the camera's Linux driver. A USB or MIPI camera can use the supported camera pipeline and encode a copy of the feed onboard. An IP camera with a compatible H.264 stream can feed the gateway directly over the robot's private network. Start with H.264 without B-frames, then measure the platform's hardware encoder and verify decode support on the operator device. [MediaMTX publishing with FFmpeg](https://mediamtx.org/docs/publish/ffmpeg) · [WebRTC codec support](https://mediamtx.org/docs/features/webrtc-specific-features#codec-support-in-browsers)
2. **Bring up ROS separately.** Verify the driver's image, calibration, optical frame and acquisition timestamps. Use ROS topic introspection to find the exact image and CameraInfo names and inspect their rate and QoS. Set `--camera-topic` and `--camera-info` on the existing observer, then select **ROS sensor stream** in the console. Validate the plain image first. For a map or path overlay, calibrate the camera intrinsics and optical-to-base transform with the camera in its mounted position, then check known floor landmarks. [ROS observer command and topic options](ros-stream-plan.md#running-the-observer) · [ROS CameraInfo message contract](https://github.com/ros2/common_interfaces/blob/jazzy/sensor_msgs/msg/CameraInfo.msg)
3. **Bring up media on the bench.** Serve the front feed from the gateway and open its WebRTC player on the operator device. Measure time to first new frame, capture-to-display latency, time to flag stopped frames and time to receive new ones after recovery. Measure latency using a visible timing target or synchronized capture timestamps with a clock-error bound. Time since the browser last presented a frame detects a stall and measures a different quantity. [MediaMTX browser playback](https://mediamtx.org/docs/read/web-browsers) · [Browser video frame callbacks](https://wicg.github.io/video-rvfc/)
4. **Connect the operator panel.** Assign one stable camera ID and label to the authorized media path. Use a browser video element with MediaMTX's WebRTC reader. Require fresh presented frames before calling the feed live. Hide the old image on interruption. Carry acquisition stamps and a reliable media-frame association for pixel overlays. Until that association is verified, keep map and video side by side and display projected overlays only on the ROS preview with its matched image. [MediaMTX standalone WebRTC reader](https://mediamtx.org/docs/read/web-browsers#webrtc-with-javascript)
5. **Add rear, then test side coverage.** Register the same slots across robot profiles. Give the selected feed the largest pane and preserve its quality first under link pressure. Offer a grid for quick coverage checks. Add left and right where actual blind spots justify them. Test an empty and loaded AMR in dim interiors, direct sun and indoor–outdoor transitions. Repeat with feed loss and a degraded link, measuring whether the operator can still read the selected view. [Camera layout tests](teleoperator-camera-layout.md) · [Bandwidth benchmark](camera-link-benchmark.md)

Beyond the bench, put viewing behind private, authenticated operator access with per-robot permissions. Test media connectivity from the intended operator network. Measure uplink headroom with navigation and telemetry running. Use TURN if the chosen network needs a relay. Keep local motion supervision independent of video and the browser. [MediaMTX authentication](https://mediamtx.org/docs/features/authentication) · [WebRTC connectivity](https://mediamtx.org/docs/features/webrtc-specific-features#solving-webrtc-connectivity-issues)

## Run the loopback transport check

From `perception-console`, run the benchmark with Node, FFmpeg with `libx264`, [MediaMTX v1.21.3](https://github.com/bluenviron/mediamtx/releases/tag/v1.21.3), and the same Playwright and Edge setup as the [camera link benchmark](camera-link-benchmark.md#reproduction). Set `RBW_MEDIAMTX`, `RBW_FFMPEG` and `RBW_PLAYWRIGHT_MODULE` to the appropriate paths if they are outside the default search locations. `RBW_CHROMIUM_CHANNEL` selects a different installed Chromium browser.

```sh
node benchmarks/camera-gateway.mjs
```

The benchmark starts a loopback-only gateway and publishes an FFmpeg test pattern in real time. It checks that several frames are presented at 640 × 360, stops the publisher, waits one second for any buffered frames, and verifies no new frames for 1.5 seconds. It then restarts the publisher at 480 × 270 and verifies at least five consecutive new frames in the same open browser page. The size change proves that the recovered feed is from the restarted source. The runner closes its browser, gateway and encoder. It needs no camera input or network service outside the computer. The fixture uses loopback TCP ports 18554 and 18889 and UDP port 18189.

## Verified result

Two runs on one Windows host used FFmpeg 8.1.2, MediaMTX 1.21.3 and Edge 158. Both presented H.264 video through the MediaMTX WebRTC player, presented zero frames in the outage window, and resumed at the new resolution. From restarting FFmpeg to five consecutive new frames, recovery took 15.911 s and 15.897 s. The operator panel needs its own frame-stall indicator and a bounded attempt to reopen the affected feed. Qualify that behavior before using video for remote assistance. The stock reader retries when the peer connection fails or closes. [MediaMTX 1.21.3 reader implementation](https://github.com/bluenviron/mediamtx/blob/v1.21.3/internal/servers/webrtc/reader.js)

This checks the standalone encoder, media gateway and browser together. A host-local run can characterize recovery in this fixture. Physical camera drivers, glass-to-glass latency, synchronized overlays, performance with navigation active, and remote link behavior need their own measurements.
