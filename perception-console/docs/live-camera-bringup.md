# Live camera bring-up

Start with one front camera and a read-only operator on the same wired network. Keep the robot stationary until the stream, calibration and link interruption checks pass. The robot profile maps camera positions to feeds, so the same console can be used on different AMRs and at indoor or outdoor sites.

| What the operator needs | Data path |
| --- | --- |
| Continuous video | Camera or onboard encoder → RTSP over the robot's local network or loopback → MediaMTX → WebRTC video in the dashboard. |
| Map and overlays | Camera driver publishes ROS 2 `Image` and `CameraInfo`. The observer uses their acquisition stamps and optical TF alongside SLAM, LiDAR and Nav2 data. Use these inputs for calibrated overlays and retain image-only viewing when registration is unavailable. |

The existing console shows a bounded JPEG preview and a calibrated path using the [ROS observer](ros-stream-plan.md#running-the-observer). **Replay** uses recorded files and a timeline. **Camera bench** opens a receive-only video session for each configured camera. A generated encoder, a replay source or a compatible physical camera can fill either slot.

## Connect the first camera

1. **On the AMR computer**, use the camera's Linux driver. A USB or MIPI camera can use the supported camera pipeline and encode a copy of the feed onboard. An IP camera with a compatible H.264 stream can feed the gateway directly over the robot's private network. Start with H.264 without B-frames, then measure the platform's hardware encoder and verify decode support on the operator device. [MediaMTX publishing with FFmpeg](https://mediamtx.org/docs/publish/ffmpeg) · [WebRTC codec support](https://mediamtx.org/docs/features/webrtc-specific-features#codec-support-in-browsers)
2. **Bring up ROS separately.** Verify the driver's image, calibration, optical frame and acquisition timestamps. Use ROS topic introspection to find the exact image and CameraInfo names and inspect their rate and QoS. Set `--camera-topic` and `--camera-info` on the existing observer, then select **ROS sensor stream** in the console. Validate the plain image first. For a map or path overlay, calibrate the camera intrinsics and optical-to-base transform with the camera in its mounted position, then check known floor landmarks. [ROS observer command and topic options](ros-stream-plan.md#running-the-observer) · [ROS CameraInfo message contract](https://github.com/ros2/common_interfaces/blob/jazzy/sensor_msgs/msg/CameraInfo.msg)
3. **Bring up media on the bench.** Serve the front feed from the gateway and open its WebRTC player on the operator device. Measure time to first new frame, capture-to-display latency, time to flag stopped frames and time to receive new ones after recovery. Measure latency using a visible timing target or synchronized capture timestamps with a clock-error bound. Time since the browser last presented a frame detects a stall and measures a different quantity. [MediaMTX browser playback](https://mediamtx.org/docs/read/web-browsers) · [Browser video frame callbacks](https://wicg.github.io/video-rvfc/)
4. **Connect the operator panel.** The console assigns each media path to a directional slot. It marks a feed as receiving after a new frame reaches the browser compositor, clears its image when frames stop, and reopens that connection. Keep projected overlays on the matched ROS preview until the media path has a verified frame-to-acquisition-stamp association. [WebRTC HTTP egress draft](https://datatracker.ietf.org/doc/draft-ietf-wish-whep/) · [Browser video frame callbacks](https://wicg.github.io/video-rvfc/)
5. **Add rear, then test side coverage.** Register the same slots across robot profiles. Give the selected feed the largest pane and preserve its quality first under link pressure. Offer a grid for quick coverage checks. Add left and right where actual blind spots justify them. Test an empty and loaded AMR in dim interiors, direct sun and indoor–outdoor transitions. Repeat with feed loss and a degraded link, measuring whether the operator can still read the selected view. [Camera layout tests](teleoperator-camera-layout.md) · [Bandwidth benchmark](camera-link-benchmark.md)

Beyond the bench, put viewing behind private, authenticated operator access with per-robot permissions. Test media connectivity from the intended operator network. Measure uplink headroom with navigation and telemetry running. Use TURN if the chosen network needs a relay. Keep local motion supervision independent of video and the browser. [MediaMTX authentication](https://mediamtx.org/docs/features/authentication) · [WebRTC connectivity](https://mediamtx.org/docs/features/webrtc-specific-features#solving-webrtc-connectivity-issues)

## Decide what to prepare before buying

| Stage | What earns a pass |
| --- | --- |
| Software, with generated video and replay | The front slot displays arriving frames, clears a frozen image, reconnects, and reports unavailable inputs independently. Replay covers recognizability and camera layout. |
| Before selecting a camera | Confirm the exact camera and driver support the intended onboard OS, interface and capture modes. Check the encoder can sustain the required resolution and frame rate with perception running. Choose the mount, field of view and enclosure for the required coverage and conditions. |
| First physical bench | Pair the camera with its driver and encoder. Confirm video and unplug/replug recovery, stable device identity after reboot, and acceptable resource use. Verify timestamps and calibrate the mounted lens and optical-to-base transform for overlays. |
| First supervised site run | Verify visibility with an empty and loaded robot, including near-ground blind spots and light transitions. Measure end-to-end delay and recovery on the intended operator network. Add rear and side views where coverage checks identify gaps. |

A camera that meets the encoder and driver requirements should connect by changing gateway and ROS configuration. Keep the model-specific configuration in the robot profile. Keep the measured calibration with the particular lens, camera and mount.

## Run the loopback transport check

From `perception-console`, run the benchmark with Node, FFmpeg with `libx264`, [MediaMTX v1.21.3](https://github.com/bluenviron/mediamtx/releases/tag/v1.21.3), and the same Playwright and Edge setup as the [camera link benchmark](camera-link-benchmark.md#reproduction). Set `RBW_MEDIAMTX`, `RBW_FFMPEG` and `RBW_PLAYWRIGHT_MODULE` to the appropriate paths if they are outside the default search locations. `RBW_CHROMIUM_CHANNEL` selects a different installed Chromium browser.

```sh
node benchmarks/camera-gateway.mjs
```

The benchmark starts a loopback-only gateway and publishes an FFmpeg test pattern in real time. It checks that several frames are presented at 640 × 360, stops the publisher, waits one second for any buffered frames, and verifies no new frames for 1.5 seconds. It then restarts the publisher at 480 × 270 and verifies at least five consecutive new frames in the same open browser page. The size change proves that the recovered feed is from the restarted source. The runner closes its browser, gateway and encoder. It needs no camera input or network service outside the computer. The fixture uses loopback TCP ports 18554 and 18889 and UDP port 18189.

To exercise **Camera bench** in the built console, start the bridge separately with these settings. Run `npm run build` first. Use the same variable names in PowerShell when running on Windows.

```sh
RBW_PORT=4197 RBW_CAMERA_SOURCE=fixture \
  RBW_CAMERA_WHEP=http://127.0.0.1:18889/front-fixture/whep npm start
```

Then run `node benchmarks/camera-gateway.mjs --console` in another terminal. Add `--mobile` to check a 390 px viewport. The benchmark starts the fixture, verifies the waiting state, measures the interrupted state and confirms recovery on the same page. To supply a physical bench feed, configure its encoder and MediaMTX path, allow the console's exact origin in the local gateway, and set `RBW_CAMERA_SOURCE=bench` and the corresponding loopback `RBW_CAMERA_WHEP` value. Open **Cameras** to see the feeds.

For two independent senders, add `RBW_REAR_CAMERA_SOURCE=fixture` and `RBW_REAR_CAMERA_WHEP=http://127.0.0.1:18889/rear-fixture/whep` to the same bridge command. Run `node benchmarks/camera-gateway.mjs --dual`, with `--mobile` for the phone layout. The bench opens with the front feed large and the rear feed beside it or below it. Use the focus buttons to switch emphasis. The test checks that switching focus keeps both sessions open, then interrupts each sender in turn. A rear-only setup also works. Assign distinct endpoints to the configured slots and set each source to `bench` for physical bench cameras.

The Camera bench receiver is scoped to a same-host gateway. It gathers ICE candidates before offering a receive-only session. Each feed's 800 ms deadline measures time since the last progressing presented frame. A miss clears that feed and starts a new connection attempt. Validating how old the captured contents are requires a separate clock and frame association. Focus changes the layout. Bitrate and cross-camera synchronization are separate integration tasks.

The [source progress check](camera-source-progress.md) adds per-picture evidence for compatible H.264 publishers. It can distinguish an updating image from a held image even while video is arriving. Conventional streams can still play with source updates unverified.

## Verified result

The tests used FFmpeg 8.1.2, MediaMTX 1.21.3 and Edge 158 on one Windows host. Each run presented zero new frames during its 1.5 s outage window and resumed at the new resolution. The stock player runs measured 15.911 s and 15.897 s from restarting FFmpeg to five consecutive new frames. The stock reader retries when the peer connection fails or closes. [MediaMTX 1.21.3 reader implementation](https://github.com/bluenviron/mediamtx/blob/v1.21.3/internal/servers/webrtc/reader.js)

| Camera bench viewport | Sender stopped to image cleared | Sender restarted to five new frames |
| --- | ---: | ---: |
| 1440 × 900 | 864 ms | 883 ms |
| 390 × 844 | 859 ms | 865 ms |

The console returned to **Receiving video** in the same page. Test timings depend on the host, encoder keyframes and retry interval. Use the bench and site checks above to qualify the physical feed.

With front and rear connected, desktop and 390 px tests switched the focused view without replacing either stream. Across four individual outages, the affected image cleared 840–967 ms after its sender stopped. The healthy camera presented 22–23 new frames during each 1.5 s quiet window, retaining its original connection. Five new frames arrived from the restarted camera at its new resolution in 927–981 ms. These are host-local measurements with independent generated sources.

The [shared link test](camera-shared-link.md) measures both feeds under one bandwidth limit and compares changing the encoder budgets in each focus direction.

This checks the standalone encoder, media gateway and browser together. A host-local run can characterize recovery in this fixture. Physical camera drivers, glass-to-glass latency, synchronized overlays, performance with navigation active, and remote link behavior need their own measurements.
