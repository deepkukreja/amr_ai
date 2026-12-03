# AMR perception audit repairs

3 December 2026

These repairs follow the [perception history audit](perception_history_audit_20261203.md). Historical split files, annotations, and checkpoints provide reproduction evidence. The replacement cohorts are for development. Their separation checks cover the training data referenced by the 45 available run records, plus recording identifiers that the source data preserves.

## Rebuilt splits

| Cohort | Verified content and intended use |
| --- | --- |
| SEW development | 414 images from five known recording sessions. Removed 1,521 byte-for-byte matches and nine further frames from known training sessions. The former V7 test alias reused the same 229 validation images and has been removed. |
| Road development | 164 reviewed frames and 329 human boxes. Removed the two images that matched training bytes under other clip IDs. Use this larger cohort for corrected historical diagnostics. |
| Manual280 tuning | 221 original training inputs plus 60 replacement validation images from 20 whole clips. Ultralytics loaded both splits with zero corrupt images. |
| Road comparison | 104 reviewed frames from clips separate from the 60 tuning images. Checked both SHA-256 and clip IDs. This is now the default for the human comparison runner. |
| Reserved road data | The separate 225-image independent review and 54-image reserve retain their existing roles. |

The local verification matched the cohorts against 20,160 recorded training image paths. Recording checks rely on the known clip and SEW session identifiers. The amounts above do not establish site or route independence when those identifiers are missing or the files have been transformed. Earlier metrics based on reused inputs describe their original runs. Existing checkpoints retain the data exposure of those runs.

From the repository root, with the authorised local data and original run records present, build the replacements with a new output directory.

```bash
.venv/bin/python -m scripts.data.repair_perception_splits \
  --output datasets/perception_splits_repaired_v1
.venv/bin/python -m scripts.evaluation.compare_human_detection \
  --models candidate --output results/local/road_repaired_comparison
```

For future Manual280 experiments, pass `data=datasets/perception_splits_repaired_v1/road_manual280/data.yaml` and a fresh run name when using the recorded recipes in the [reproduction guide](research_reproduction.md). To reproduce the original road comparison explicitly pass `--dataset datasets/indian_manual_eval_v1`. For the corrected full 164-image diagnostic pass `--dataset datasets/perception_splits_repaired_v1/road_development`.

At 0.25 confidence and 0.50 matching IoU, the unchanged road candidate matched 110 of 221 reviewed human boxes on the 104-image comparison, with 81 unmatched predictions. On the full 164-image corrected diagnostic it matched 161 of 329, with 120 unmatched predictions. Matching combined person and rider boxes as humans. The local outputs contain checkpoint, manifest, and annotation hashes.

The SEW evaluation loaded all 414 images and 901 reviewed person boxes with zero corrupt files. At image size 960, the existing V6 Real, V7 Lowlight Final, and V10 Balanced Replay checkpoints scored 25.06%, 23.67%, and 22.81% person mAP50–95, respectively. The local comparison summary records the checkpoints and cohort hashes.

## SEW labels and archived configs

The repair reprojected all 400 affected person-crop annotations from their source frames after verifying the crop offsets against the image pixels. It also corrected two subpixel boundary overruns in the rain variants. The crop manifest records the parent hash and offsets for each recovered crop. There were zero unresolved crops, and all corrected boxes passed geometry checks.

Of the repaired crops, 161 have a parent image whose bytes match a frame from the new SEW evaluation cohort. Keep those crops out of training for any model evaluated on that cohort. Check the remaining parents for shared recordings before using any repaired crops in training.

Forty-two session YAMLs used paths under a deleted temporary directory. Their original YAMLs were backed up and all 42 replacements were checked through the Ultralytics data resolver. The repaired YAMLs reference the local session image directories and declare only a validation split.

```bash
.venv/bin/python -m scripts.data.repair_sew_crops \
  --output datasets/sew_crop_labels_repaired_v1
.venv/bin/python -m scripts.data.repair_perception_splits \
  --repair-sew-session-yamls --output datasets/sew_legacy_yaml_backup_20261203
```

## ROS detector

The detector converts ordinary RGB, BGR, and grayscale ROS images directly to the BGR array used by YOLO. This removes the detector's dependency on the incompatible system `cv_bridge` binary in the NumPy 2 model environment. Depth fusion retains its system ROS dependencies.

The actual detector node received padded RGB messages through ROS 2 and used the general YOLO checkpoint on CPU. Two valid messages each published five detections and preserved the incoming camera header. The node skipped a truncated message between those two valid messages and recovered on the next one. This exercised synthetic camera input on the laptop.

`python3 -m pytest -q tests` passed all 190 source tests.
