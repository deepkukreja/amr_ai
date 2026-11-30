# Indian-road rider label audit

This is the first implementation step of the [Indian-road rider plan](indian_road_rider_plan.md). The audit uses 40 real Indian dashcam images from 40 distinct local clips. It includes 18 daytime, 15 night and seven dusk frames. The image bytes and previous annotations were hashed and checked again before scoring. The 24 frames drawn from training clips and the 16 legacy development frames retain those roles.

## Review outcome

The assistant visually checked each frame for pedestrians, riders, bicycles and motorcycles. Where clear, it drew or accepted a visually checked visible-extent box. Pinned detector proposals and previous boxes served as aids. Four legacy development frames were viewed without overlays before checking proposed labels and enlarged crops. This was one review process. Independent human adjudication is future work.

| Source role | Frames checked | Frames with complete four-class coverage |
|---|---:|---:|
| Prior training clips | 24 | 4 |
| Legacy development | 16 | 3 |
| Total | 40 | 7 |

Across complete and partial frames, the audit recorded 72 pedestrian, 45 rider, 38 motorcycle and eight bicycle boxes. These are visible positive observations. Glare, dark areas, occlusion and overlapping vehicles leave uncertain classes on many frames. Class coverage is explicit in each local review. Use the incomplete frames for review and diagnostics. Ordinary YOLO training needs complete labels for the target categories. Only the four complete training-clip frames are applicable to that pool at this stage. The wider batch should prioritize clearer bicycles, hard negatives such as pedestrians beside parked bikes, and motorcycle boundaries where riders overlap.

## Compare the same riders under both box conventions

Of 24 legacy rider labels on 16 development frames, 16 riders across nine distinct clips could be linked to the same visible person with a separate revised box. Other legacy labels were left outside the paired metric because the corresponding person or visible extent was ambiguous. The existing Indian-road candidate ran once over the 16 images at 960 px. Both sets were scored from the identical predictions, at confidence 0.25, NMS IoU 0.70 and one-to-one matching IoU 0.50.

| Outcome | Riders |
|---|---:|
| Matched under both conventions | 5 |
| Matched under legacy only | 3 |
| Matched under revised only | 2 |
| Matched under neither | 6 |
| Total paired riders | 16 |

The model matched 8/16 riders with legacy boxes and 7/16 with visible-extent human boxes. Five individual matches changed. Some old labels covered only the torso and others included more of the vehicle. This shows that label geometry changes individual match outcomes in this subset. The small subset and its incomplete class coverage limit conclusions about the larger transfer gap. The paired result reports recall on linked riders. Use fully reviewed frames for precision and false-positive rates.

## External evaluation and reproduction

The configured Hugging Face session received HTTP 403 for the pinned Third Eye Labs annotation file. Activation of dataset access is needed to check the benchmark IDs for overlap and reserve the independent evaluation. The local development audit can be repeated separately. [Third Eye Labs benchmark](https://huggingface.co/datasets/thirdeyelabs/indian-road-benchmark)

With the project's local Indian-road source data and pinned candidate installed, run from the WSL checkout:

```bash
.venv/bin/python -m scripts.data.indian_rider_label_audit \
  --output datasets/indian_rider_label_audit_v1
.venv/bin/python -m scripts.evaluation.score_indian_rider_label_audit \
  --audit datasets/indian_rider_label_audit_v1 \
  --output results/local/indian_rider_label_audit_v1/evaluation.json
```

The first command stages pending review files and grid previews. The second reads completed local reviews. Set `reviewed` after visually inspecting the frame, keep its supplied image hash, declare complete per-class `coverage`, and record visible positives in `boxes` with normalized XYXY coordinates. The `rider_pairs` list links zero-based `legacy_index` and `review_index` values for the same visible rider. Images, individual boxes and the full review records stay local.

Selection SHA-256 `b27b1978e0e7e42b2e11072adaeb3e04a9cbed1f44aa4a0cbf92f58eaa694166`. Pinned scorer checkpoint SHA-256 `2f160e4b51e918d99cd009940bcc6c99e2fc394ff86dc29ebbb60a27359ec7f1`.

## Training-label expansion on 30 November 2026

Scanned 229 eligible local images in 65 clips using the pinned COCO and Indian-road models. These clips exclude the first audit, the existing tuning clips and the existing Indian-road development clips. The scan used the previously reviewed training images and the pending image-only collection. COCO proposals at 1280 px helped locate bicycles and motorcycles. The road candidate at 960 px and the old reviewed human boxes helped find rider scenes. Model outputs served as visual review candidates.

Visually reviewed 27 candidate images from 27 different clips. Twenty-six were daytime and one was night. The priority was identifiable bicycles, powered two-wheelers, and nearby pedestrians around parked bikes. The review corrected bicycle suggestions on powered bikes, rejected a large three-wheeler proposal, and found riders in scenes suggested as rider negatives. Glare, shadows, and overlapping riders or vehicles left incomplete coverage in 17 frames. Ten new frames had complete four-class coverage. The visual decisions and any unaccepted suggestions are kept in local review files.

The first local training export combines the four complete training-clip reviews from the initial audit with these ten. The exporter skips incomplete reviews, verifies image hashes, records review hashes, checks that source clips belong to the previous training partition, and keeps one image per clip. The 16 label-bridge frames retain their development role. A separate check confirmed zero clip overlap with the known development and independent-test indices. The Ultralytics loader scanned all 14 images, found two verified empty frames, and reported zero corrupt files.

| Sealed training-only set | Count |
|---|---:|
| Frames and distinct clips | 14 |
| Pedestrians | 6 |
| Riders | 13 |
| Bicycles | 9 |
| Motorcycles | 7 |
| Verified empty frames | 2 |

There are 11 daytime, two night and one dusk frames. This is a small reviewed seed for expansion. More diverse examples, especially night/dusk riders and pedestrian hard negatives alongside parked two-wheelers, are needed for the two matched training runs. The configured Hugging Face session returned 403 for both the pinned and current benchmark revisions. Independent evaluation remains pending access and a clip-overlap audit. [Third Eye Labs benchmark](https://huggingface.co/datasets/thirdeyelabs/indian-road-benchmark)

Export from the complete local review files with:

```bash
.venv/bin/python -m scripts.data.seal_indian_rider_training \
  --batch datasets/indian_rider_label_audit_v1 \
  --batch datasets/indian_rider_label_wave2 \
  --output datasets/indian_rider_four_class_train_v1
```

Manifest SHA-256 `651992af33edd88ace9a943854bfffc457f38578871f20077a51b1d1d83b8f33`.

## Low-light training and fresh evaluation clips

The next training review prioritized night and dusk. Four of ten visually checked frames had complete coverage of pedestrians, riders, bicycles and motorcycles. All four additions are night frames, with seven riders and six motorcycles. Heavy occlusion or glare kept the other six out of the training export. The expanded set has 18 images across distinct clips, with 11 daytime, six night and one dusk. Ultralytics loaded all 18 images with two verified empty frames and zero corrupt files. A separate check against 113 previously indexed evaluation clips found zero overlap.

To reproduce the training export, add `--batch datasets/indian_rider_label_wave3_lowlight` to the command above and use `--output datasets/indian_rider_four_class_train_v2`. Its manifest SHA-256 is `1b7984b24031c96ad8c54788ef55753a4cf1d108726115bb500f5e01d55b2224`. It contains six pedestrian, 20 rider, nine bicycle and 13 motorcycle boxes. The matched training comparison is pending a larger reviewed pool.

The initial 20 cached source shards accounted for 264 previously indexed clips. Four additional public shards, 21, 22, 24 and 25 at revision `f9e0a43dcb47c92afd1209de5a35cd5af19438f4`, supplied 54 further clips with no clip ID shared with the old pool or the training export. The staging command picked the middle frame in numeric order from each clip before any detector output or annotation was examined. All 54 JPEGs decoded successfully and their hashes matched the manifest. None matched the bytes of any of the 20,000 JPEGs in the older source shards. The publisher's metadata gives 33 daytime, 14 night, five dusk and two dawn frames. The reserve provides clip-level separation. The recordings have no verified route-level split. Keep the four source shards out of training and threshold tuning. [Third Eye Labs Indian Road Dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/tree/f9e0a43dcb47c92afd1209de5a35cd5af19438f4)

Run the staging command with the four cached TAR paths, their pinned `annotations/scene_attributes.json`, and the local historical CSVs with a `clip_id` column. The local overlap check also covered the previous audit selections, both reviewed training exports and all clips from shards 0–19.

```bash
.venv/bin/python -m scripts.data.stage_indian_road_reserve \
  --archive "${reserve_archives[@]}" \
  --scene-attributes "$scene_attributes" \
  --exclude-manifest "${historical_clip_csvs[@]}" \
  --output datasets/indian_road_eval_reserve_v1
```

Reserve manifest SHA-256 `608ba907788364e9937638c4bb5697f3d5ce26337643f06105cbab3865287248`. A first visual pass covered 13 reserve frames without detector proposals or source boxes. Draft positives include four pedestrians, 19 riders, two bicycles and 19 motorcycles. One scene has a printed motorcycle beside a real motorcycle and rider, which provides a useful false-positive check. Every reviewed frame still had incomplete overall coverage. The drafts support further annotation. Define and review explicit ignore regions for distant, dark or occluded targets before scoring false positives and misses. The publisher's separate benchmark annotations still return HTTP 403. [Third Eye Labs benchmark](https://huggingface.co/datasets/thirdeyelabs/indian-road-benchmark)
