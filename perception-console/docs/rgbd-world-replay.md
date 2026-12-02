# RGB-D world replay

The read-only `/rgbd` view can load all 449 source frames from THUD++ Store Capture 2. **Split**, **Camera**, and **Depth** use one timeline for the decoded RGB frame, person boxes, current depth cloud, camera pose, and mask-based person markers. The desktop layout opens in Split and narrow screens open in Camera. Use the timeline or the previous and next frame buttons to inspect a moment, then switch layouts to see the same frame. Select **Enlarge** to inspect the camera in a dialog. [THUD++ paper](https://arxiv.org/html/2412.08096)

**Follow** is the default depth viewpoint. **Overhead** and **Perspective** show more of the site. A 2D overhead rendering is available when WebGL is unavailable. The line traces the recorded camera path. Its gaps preserve unavailable poses.

When the recording includes a **Recorded site** layer, it adds stable context from repeatedly observed RGB-D samples in the same coordinates. Switch it off to inspect the selected frame’s depth alone. The layer uses viewpoints across the full recording and can remain visible during a frame’s depth or pose gap. It provides replay context. The current frame supplies the person markers and current depth.

## Frame and depth contract

The importer pairs RGB, millimetre depth, and a camera-to-dataset-world pose by their archive frame index. Playback assigns 67 ms per index. The export supplies poses by frame number and the replay clock records those indices. Each retained pose has a matching index and a proper rigid transform. [Pose direction check](foreground-depth-evaluation.md#camera-to-world-pose-check)

YOLO26s supplies person boxes and YOLO26n-seg supplies masks. The importer uses the same one-to-one box pairing and eroded-mask depth guard as the benchmark. Each anchor is an observed foreground pixel whose depth is closest to the supported mask median. Depth measures optical-axis distance. The browser applies the frame’s rigid transform to the sampled depth and person points for placement in the recorded world. The cloud uses every 32nd native depth row and column. Geometry describes the current view, with the recorded path as a stable reference.

The bridge returns geometry and frame indexes in the replay manifest. It serves JPEG bytes by index on demand. The browser commits the camera and world together after decoding the matching image. A missing depth frame clears depth points and person anchors while retaining the camera pose. A missing pose also clears the world camera marker and heading. The camera image and boxes can still be viewed in either case. A detected person with insufficient mask depth has no 3D marker.

## Run locally

From the `amr_ai` checkout, set `archive` to the THUD++ `RGB-D.zip`, `segmenter` to the verified YOLO26n-seg checkpoint, and `out` to an existing local output directory. Both model checksums are enforced.

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -B perception-console/benchmarks/record_rgbd_world.py \
  "$archive" weights/yolo26s.pt "$segmenter" "$out/replay.json" --inject-dropouts

cd perception-console
npm ci
npm run build
RBW_RGBD_CAPTURE="$out/replay.json" npm start
```

Open the address printed by the bridge. A loaded dataset-world recording opens at `/rgbd` from the home address. Use **Robot view** to open the scenario console and **Replay** to return to the recording. The **Source** selector groups simulations, recordings and the ROS stream when available. Selecting a source updates the address so it can be reopened directly. The optional `--inject-dropouts` flag adds clearly labelled depth loss at frame 56 and pose loss at frame 216. Generated captures and checkpoint files stay local. The bridge also accepts the earlier camera-relative replay.

To add the site layer, run the following from the checkout and point `RBW_RGBD_CAPTURE` to `replay-with-site.json`.

```bash
OPENBLAS_NUM_THREADS=1 .venv/bin/python -B perception-console/benchmarks/record_rgbd_site.py \
  "$archive" "$out/replay.json" "$out/replay-with-site.json"
```

The exporter samples every fourth frame with usable depth and a matching pose. It excludes pixels inside padded person boxes and retains up to 24,000 colour samples. Each retained 8 cm voxel needs depth observations from at least three distinct frames spanning 500 ms or more. Its RGB and XYZ values come from the same observed pixel. The Store Capture 2 replay produced 4,935 retained samples from 111 sampled viewpoints. Occlusions and missing observations can leave gaps, and residual moving objects can remain after filtering.

## Verification

The local run loaded all 449 consecutive frames and retained 448 exact-index poses. It showed mask-based world markers in 135 frames. All 175 retained anchor depths, including the optical anchor on the missing-pose frame, matched a recorded depth sample in the 3 × 3 patch around their reprojected pixel. In 43 frames with boxes, a pose and a depth cloud, no person mask produced a supported anchor. Depth and pose recovered at frames 57 and 217 respectively. Desktop and mobile browser checks exercised paired seeking, playback, the dropout states and recovery. The camera-relative baseline also passed its browser check. The 41 console tests, six Python tests, and production build passed.

This pilot places observations in the dataset’s own world coordinates. A live AMR map view still needs camera and LiDAR acquisition timestamps, measured optical-to-base extrinsics, and map transforms from a common capture. Person depth and pose consistency to date cover a recorded indoor sequence.
