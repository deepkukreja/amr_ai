# RGB-D detection replay

The read-only `/rgbd` page pairs an RGB frame and model-produced person boxes with a camera-relative depth cloud and sampled depth markers. Play and seek move both panels together. The two viewpoints share the same geometry. This pilot uses the real indoor Store, Dynamic, Capture 2 sequence from THUD++. [Dataset paper](https://arxiv.org/html/2412.08096) · [Publisher repository and downloads](https://github.com/jackyzengl/THUD-plus-plus)

## Source and run

The importer selects every eighth frame from 0 through 448. Matching filenames identify depth and RGB from the same sample. An RGB hash carries that pairing through inference and import. Replay uses an assigned 200 ms per sample. All ROS stamps in this run derive from that index. Source geometry uses the archive's 960 × 540 intrinsics and 16-bit depth with scale 0.001 m. The preview JPEGs are 640 × 360 and box geometry retains native image coordinates.

The first process runs YOLO26s person-only inference on CPU with input size 640 and a confidence threshold of 0.25. The second uses the existing `amr_detector.depth_fusion_3d` ROS 2 node. It publishes CameraInfo, depth and stamped Detection2DArray, then checks the Detection3DArray stamp and output frame. The viewing frame shares the depth camera's optical axes and origin. The point cloud samples the current depth image on an 18-pixel grid.

Run from the `amr_ai` checkout in a local ROS 2 Jazzy environment with `vision_msgs`, OpenCV and the project's inference environment already installed. Set `archive` to the local THUD++ `RGB-D.zip` and `out` to a local directory for generated files. Use an unused local ROS domain.

```bash
.venv/bin/python -B perception-console/ros/replay_rgbd.py infer \
  "$archive" weights/yolo26s.pt "$out/inference.json"

source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=132 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export PYTHONPATH="$PWD/ros2_ws/src/amr_detector:${PYTHONPATH:-}"
python3 -B perception-console/ros/replay_rgbd.py fuse \
  "$archive" "$out/inference.json" "$out/replay.json"

cd perception-console
npm ci
npm run build
RBW_RGBD_CAPTURE="$out/replay.json" npm start
```

Open `/rgbd` on the port printed by the bridge. The loader validates frame order and rejects depth markers attached to a frame with no depth. Leave `RBW_RGBD_CAPTURE` unset when the dataset is unavailable. Generated images, point samples and model weights stay local.

## Observed results

| Check | Result |
| --- | --- |
| Frame pairs | 57 |
| Model boxes eligible for annotation matching | 31 |
| Publisher People rectangles | 24 |
| Confidence-ordered matching at IoU ≥ 0.50 | 23 matched boxes, 8 unmatched predictions, 1 unmatched label |
| Boxes with finite ROS-fused depth, before fault injection | 25 of 31 |
| Box-centre geometry reprojection | Under 1 px for all 25 markers |
| Distance from depth samples to nearest publisher cloud point | Per-frame medians of 5.5–11.6 mm at frames 40, 48, 56, 64, 240 and 288 |
| Injected zero depth at frame 56 | RGB and person box remain, cloud and sampled depth clear |
| First recovery at frame 64 | Cloud and sampled depth return |

The checkpoint SHA-256 was `646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b`. Ultralytics 8.4.156 and PyTorch 2.11.0+cu128 ran inference on CPU. The fusion source came from `f95604ba28e0ee44c191ffd29bf4f0e5a4e9375f`. Publisher point coordinates map to optical coordinates as `(x, -z, y)`. The comparison uses the original depth at frame 56. Its result checks units and axes against the dataset export.

Each marker shows optical-axis depth from a valid 7 × 7 patch at the box centre. The patch can sample background, and missing depth can leave a valid box without a marker. Reprojection checks coordinate consistency. Object-level depth accuracy and generalization across sites remain unmeasured. The next comparison should use a foreground mask or depth cluster, scored against published 3D person annotations where comparable. The move to map-relative display needs recorded poses with checked timestamps and coordinate frames. Route and LiDAR layers can then use the existing doorway observer and replay contract.
