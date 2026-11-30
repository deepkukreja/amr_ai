# Person depth and pose evaluation

YOLO26n-seg instance masks were the strongest candidate for measuring person surface depth in the THUD++ Store Capture 2 replay. The next map-relative prototype can use the matched mask estimate when valid depth supports it and leave depth unknown when support is missing. The existing browser replay is the box-centre baseline. The small test covers one indoor sequence. [THUD++ paper](https://arxiv.org/html/2412.08096) · [Official YOLO26 release](https://github.com/ultralytics/assets/releases/tag/v8.4.0)

## Depth comparison

The benchmark keeps YOLO26s person boxes from the [57-frame RGB-D replay](rgbd-detection-replay.md). It pairs boxes to publisher People rectangles at IoU ≥ 0.50, in descending detection confidence and with each rectangle used at most once. The predicted masks use a separate one-to-one match between YOLO26s boxes and YOLO26n-seg boxes at the same threshold. The segmenter runs on CPU at input size 640, score threshold 0.25 and native-image mask output.

- **Centre patch** takes the existing ROS fusion median from a 7 × 7 patch at the box centre.
- **Depth cluster** searches the inner 60% of the box in each dimension for the nearest 250 mm interval that contains at least 20 valid pixels and 10% of that crop.
- **Person mask** erodes the model mask by one pixel inside the detector rectangle and takes the median where at least 20 pixels and 10% of the eroded mask have valid depth. Boxes without a matching mask or sufficient depth stay unranged.

The reference is the median valid optical depth on publisher-annotated People pixels within each matched rectangle. The Capture 2 export uses grey value 72 for the People silhouette. The reference uses the same one-pixel erosion and depth support guard as the mask method. This scores surface selection against publisher labels on the same depth sensor. Absolute sensor accuracy and person-centre position remain unmeasured. Twenty-two of the 23 matched boxes had enough reference depth.

| Estimator | Returned a depth | Within 25 cm, including missing cases | Median error on 18 shared estimates | P90 on the same 18 |
| --- | --- | --- | --- | --- |
| Centre patch | 20/22 | 16/22 | 6.50 cm | 49.54 cm |
| Depth cluster | 21/22 | 15/22 | 6.85 cm | 57.80 cm |
| Person mask | 19/22 | 19/22 | 1.20 cm | 9.32 cm |

At frame 216 the annotated surface was 0.73 m deep. The centre patch returned 1.37 m and the person mask returned 0.72 m. Across the eligible set, the cluster underestimated depth by more than 25 cm in six cases. One unmatched 2D prediction also received a mask-based depth, so mask agreement cannot establish whether a person is present. After the first frame, the local CPU segmenter took 72.4 ms median and 103.1 ms P90 per image in the observed run, including model preprocessing and mask postprocessing. Operator display latency and onboard performance need separate measurement.

## Camera-to-world pose check

The capture exports a rigid pose matrix per frame. Checked 56 pairs at each of two strides by reprojecting valid depth outside the publisher’s person silhouettes into the second image. The score counts samples that reproject within the image to valid depth with a residual ≤ 10 cm, divided by all source samples. The observed error is the median of per-pair absolute depth medians where the target supplied a valid sample. This test compares reported pose direction against identity and inverse-pose controls. It does not reconstruct a SLAM map.

| Frame spacing | Pose interpretation | Samples within 10 cm | Median observed error |
| --- | --- | --- | --- |
| 1 | Camera to dataset world | 50.9% | 4.27 cm |
| 1 | Identity | 36.2% | 11.25 cm |
| 1 | Inverted pose | 12.9% | 27.14 cm |
| 8 | Camera to dataset world | 7.7% | 18.21 cm |

The adjacent-frame result supports using the archive matrices as `T_dataset-world_from_optical` in a dense replay. The sparse replay shows limited overlap and larger residuals. The local export identifies poses and images by frame index. The paper reports 0–3 frames of alignment uncertainty in the real collection before its pose interpolation procedure. Use acquisition timestamps and a verified optical-to-base transform for the AMR’s SLAM and LiDAR integration. [THUD++ real-world acquisition](https://arxiv.org/html/2412.08096#S3.SS1)

## Reproduce locally

Run from the `amr_ai` checkout. Set `archive` to the THUD++ RGB-D ZIP, `inference` to the fixed `inference.json` from the RGB-D replay, `weights` to the official YOLO26n-seg checkpoint, and `out` to an existing local output directory. These commands use the existing inference environment and numerical depth helper. The two JSON reports contain local experiment data.

```sh
export PYTHONPATH="$PWD/ros2_ws/src/amr_detector:${PYTHONPATH:-}"
.venv/bin/python -B -m unittest discover -s perception-console/benchmarks -p test_foreground_depth.py
.venv/bin/python -B perception-console/benchmarks/foreground_depth.py \
  "$archive" "$inference" "$weights" "$out/foreground-depth.json"
.venv/bin/python -B perception-console/benchmarks/rgbd_pose_registration.py \
  "$archive" "$out/pose-verification.json"
```

The checkpoint SHA-256 is `361fbfabab285c3237700b6bb91d7ecfa602cd945fffda8dbe1242829b71e73f`. Inference ran with Ultralytics 8.4.156, PyTorch 2.11.0+cu128 and eight effective CPU threads. [Public checkpoint](https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n-seg.pt)
