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

## Ignore-region scoring pilot

A second visual pass marked 21 local ignore regions on the 13 pilot frames before running either model. Coverage now means that the named class was checked outside its ignore regions. Keep a class out of coverage if an image cannot be reviewed reliably for that class. Twelve frames qualified for all four classes under this protocol. One glare-obscured night frame had no scorable classes. The other 41 reserve clips are outside the pilot and were left unscored.

The scorer uses one-to-one matches at IoU 0.50 within each class. After matching, it ignores an unmatched prediction if at least half of its own area intersects one ignore region for that class. A confirmed box still contributes a match or a miss when it overlaps an ignore region. The report gives per-class support, unmatched predictions per scorable frame, and counts by lighting. This is fixed-threshold diagnostic scoring. The publisher benchmark separately specifies its own COCO-style AP protocol. [Third Eye Labs benchmark](https://huggingface.co/datasets/thirdeyelabs/indian-road-benchmark)

The pinned Indian-road and BDD100K checkpoints ran locally with Ultralytics 8.4.156 at 960 px, confidence 0.25 and NMS IoU 0.70. The Indian-road checkpoint has pedestrian and rider classes. Both models evaluated the same class-supported frames for those two labels.

| Class | Indian-road matched / reviewed | Indian-road unmatched | BDD100K matched / reviewed | BDD100K unmatched |
|---|---:|---:|---:|---:|
| Pedestrian | 2 / 4 | 3 | 2 / 4 | 1 |
| Rider | 11 / 19 | 2 | 12 / 19 | 3 |
| Bicycle | — | — | 2 / 2 | 1 |
| Motorcycle | — | — | 5 / 19 | 0 |

With the same predictions and coverage, the ignore regions removed 13 unmatched Indian-road predictions and 21 unmatched BDD100K predictions. All matches and misses stayed the same. Only three reviewed night riders were available, with two matches for the Indian-road candidate and one for the BDD100K pilot. The sample, single review process and unresolved regions limit the result to an annotation and scoring diagnostic. Keep these 13 frames outside training and threshold tuning. Continue blind annotation on the other 41 reserve clips and prioritize motorcycles and night riders in further checks.

To reproduce a score from the fixed local prediction file, run:

```bash
.venv/bin/python -m scripts.evaluation.score_indian_road_reserve \
  --manifest datasets/indian_road_eval_reserve_v1/pilot_manifest.json \
  --reviews datasets/indian_road_eval_reserve_v1/pilot_masked_reviews.json \
  --predictions results/local/indian_road_masked_pilot_v1/bdd100k_predictions.json \
  --output results/local/indian_road_masked_pilot_v1/bdd100k_rescore.json
```

Reviews and prediction `frames` are keyed by image SHA-256. A review declares `reviewed`, `image_sha256`, `coverage`, `boxes` and `ignore_regions`. Each region has normalized XYXY `box` coordinates and a `labels` list. A prediction file declares supported `classes`, a `protocol` object with the checkpoint and inference settings, and `frames` of normalized detection boxes. The CLI verifies every image hash and the exact set of frame keys.

Pilot manifest SHA-256 `b4a3077591175665a68dfe2b300291e3a72c8594ed8f2dbca378468f7943432b`. Frozen masked reviews SHA-256 `4595c7b9dac51ea6d8ac839979e70ea8935d880c9fe9e163aef184e622f525e3`.

## Training and reserve expansion on 2 December 2026

The training review drew 11 frames from 11 unused clips already assigned to the training partition. Seven were daytime and four were night. A closer pass examined alternate frames from all four night clips and inspected three crops from the daytime frames. The night clips yielded one clearly visible scene without any of the four target classes. The close views also distinguished a pedal bicycle from a motorcycle proposal and resolved the cyclist and pedestrians beside a stairway.

Four examples met the complete four-class review requirement. They consist of one full daytime frame, two daytime crops and the clearer night frame. Each crop was reviewed as its own image. The local selection records the source image hash and original pixel crop bounds. The sources remain in the original training clips, and a crop is used only where the full image was excluded. This preserves one example per clip.

The v3 export contains 22 images across 22 clips, with 14 daytime, seven night and one dusk. It contains eight pedestrian, 25 rider, 11 bicycle and 16 motorcycle boxes, plus three verified empty frames. Ultralytics loaded all 22 with zero corrupt images. The training groups are disjoint from 167 known evaluation and reserve clips. The manifest SHA-256 is `c023fa85e2fee3b17c7c720f52d5ab3400b39e4141d0fcac3fde9c1ee8bd06f9`.

To reproduce, add `--batch datasets/indian_rider_label_wave4` and `--batch datasets/indian_rider_label_wave4_derived` to the v2 export and use `--output datasets/indian_rider_four_class_train_v3`.

A separate blind review covered six more reserve clips selected in manifest order within lighting quotas. Five were scorable with 11 local ignore regions across the batch. The new scorable images contain six pedestrians, two riders and two motorcycles. The sixth image was too dark for dependable coverage. The new batch remains free of detector predictions. Of the 54 reserve clips, 19 have now been reviewed, 41 remain unscored by a model, and 35 still need a first review. The new batch manifest SHA-256 is `b018f85dd9d30ee421cfcb7466af44074994fcef551dfadc5615b9fd81bcc336`. Masked reviews SHA-256 is `4e2a5ea0451e339b68d0bc41827a650526e83eebc352edf1546fa2e78604e44f`.

The night subset contains eight riders, seven motorcycles and zero bicycles. The single dusk image is a verified empty frame. The next training acquisition targets visible night and dusk riders and two-wheelers in fresh clips from the pinned source release. A check across eight cached shards showed that clip position in the publisher's scene metadata does not predict shard position. Screen downloaded shard members using the scene tags and exclude all prior reserve clips, including repeats across shard boundaries. Review representative frames for the four classes before admission, and retain the reserve for a fixed comparison after annotation. Continue the two-initialization training plan once the reviewed pool and evaluation support are large enough to judge a change.

Acquisition started with source shards 80 and 144. The first intact archive members yielded nine JPEGs across three fresh low-light clips, two night and one dusk. The clip IDs were checked against 318 previously indexed clips, and the selected bytes were checked against the existing training export and reserve. The first preview includes a night scene with parked motorcycles and nearby pedestrians. All nine images remain training review candidates. The acquisition manifest records the source revision and archive state, and has SHA-256 `cfa51d6fb6d3400c616a3e0acc7a7bd1bce3360363326efaa6988b7ed0943edb`.

## First reviewed example from the fresh acquisition

Visual review covered nine candidate frames from three new source clips. One night frame had complete four-class coverage. It contains three parked motorcycles and two pedestrians, including a motorcycle seen behind a gate. Glare, overlap and reflections prevented a complete review for the other two clips.

The exporter now accepts an explicit acquisition manifest paired with the full evaluation reserve. A fresh image must match an entry by source path, clip ID and SHA-256. Historical clip indices, reserve clips and reserve image bytes are excluded. The output records the acquisition and reserve manifest hashes. A review with ignore regions stays outside ordinary YOLO training. Running the old command without the acquisition flags reproduced the previous v3 manifest byte for byte.

Add `--batch datasets/indian_rider_label_wave5_fresh` to the v3 export and supply:

```bash
--acquisition datasets/indian_road_training_acquisition_0080_0144/manifest.json \
--reserve datasets/indian_road_eval_reserve_v1/manifest.json \
--output datasets/indian_rider_four_class_train_v4
```

The v4 training export has 23 images and distinct clips, with 14 daytime, eight night and one dusk. It contains 10 pedestrians, 25 riders, 11 bicycles and 19 motorcycles. The full YOLO loader found three empty images and zero corrupt files. An independent check found no group overlap with the 167 known evaluation clips and no image hash overlap with the full reserve. Manifest SHA-256 `1014f5e8e4c052d9aec9c4287440c66284037e0c341ade05d3b0f210d176aaef`.

Six more holdout clips received a visual review without detector suggestions. Four frames are scorable, with four riders and four motorcycles across the batch. The two unscorable night frames had extensive glare. The new batch uses nine localized ignore regions. The reserve now has 25 reviewed clips, 21 scorable frames across the three batches, and 29 clips awaiting review. The original 13-image diagnostic remains the only batch with detector outputs. New wave manifest SHA-256 `1ff3a54673935ad779773e02c17d198ec131dda99af9169caeb768bd0979ff47`. Reviews SHA-256 `11ee17019a154e5aefebdde13dca3f32044beba18cd4628d9fc1614a4b92e429`.

The fresh intake improves coverage of parked motorcycles at night. The largest gaps remain mounted riders at dusk and bicycles under low light. Continue targeting those scenes as the rest of the source archives become available.

## Completed archive intake and site overlap correction

Both pinned source archives finished downloading. Their byte counts and SHA-256 matched the publisher's cache identifiers. Screening both complete shards found 32 additional eligible clips beyond the prefix intake, including seven night and four dusk clips. Publisher proposals helped rank 36 images from 26 clips for visual review.

A separate visual pass found the same driveway, fixed structures and parked vehicles in a v4 night training frame and a reserve frame under a different clip ID. It also linked two distinct reserve clips showing the same bridge and nearby traffic. Both links were missed by the image hashes and by a preliminary feature-matching shortlist. Visual inspection of the 11 software-flagged pairs found no further confirmed links. This checks specific overlaps. Recording routes remain unavailable for full route separation.

The site-screened reserve manifest records both links. The training exporter now rejects a training clip linked to a known reserve clip. The driveway training frame is excluded from v5. The second bridge frame stays in the reserve with no scoring coverage so the same traffic sequence contributes once. Keep the older manifests for provenance and use the site-screened versions for future exports.

Four lossless crops add four mounted riders, three motorcycles and the first reviewed low-light bicycle to the training pool. Two crops are night and two are dusk. Pixel comparison verified each crop against its hashed parent image. The resulting training export has 26 images across 26 clips, with eight pedestrians, 29 riders, 12 bicycles, 19 motorcycles and three verified empty images. The v5 manifest SHA-256 is `b4c41d35ad4e5207916317f36dcb8b8e5a578c80a4febe71fa49797d0d38e9f6`.

To reproduce v5, use the v3 review batches, add `--batch datasets/indian_rider_label_wave6`, and supply:

```bash
--acquisition datasets/indian_road_training_acquisition_0080_0144/site_screened_manifest.json \
--reserve datasets/indian_road_eval_reserve_v1/site_screened_manifest.json \
--output datasets/indian_rider_four_class_train_v5
```

The new six-frame blind review yielded five scorable frames, with two pedestrians, two riders and six motorcycles. One frame was held out from scoring because of the bridge match. The reserve now has 31 reviewed clips, 26 scorable frames and 23 clips awaiting first review. The original 13-frame pilot remains the only batch with model predictions. Review manifest SHA-256 `9289e98d538f4830bac80fca3833ba2eb8299527c5da3ce390992348687c2e01`. Reviews SHA-256 `f79a2381e89830c636626dc55394f1c9128f00c372a422efe6263a674f3e89b1`.

## First visual review complete for the road reserve

3 December 2026

The final review covered the remaining 23 clips without detector proposals or source boxes. The assistant checked the original frames, enlarged uncertain regions and inspected overlays of the new labels. Local ignore regions mark occlusion, distance and glare. One of the two newly reviewed night frames had insufficient visibility for scoring.

| Cohort | Frames reviewed | Frames with coverage for all four classes | Pedestrian boxes | Rider boxes | Bicycle boxes | Motorcycle boxes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Final review wave | 23 | 22 | 14 | 24 | 1 | 31 |
| Full reserve | 54 | 48 | 26 | 51 | 3 | 62 |

The full reserve has 33 scorable daytime, eight night, five dusk and two dawn frames. There are 91 local ignore regions, including 41 in the final wave. Nine scorable frames have zero confirmed targets outside their ignore regions. These results measure annotation coverage. The three bicycle labels and eight usable night frames support limited conclusions, and independent human adjudication remains pending.

All 54 image hashes match the screened manifest. The checked reserve and current 26-image v5 training export share zero clip IDs or exact image hashes. A local feature-matching pass tested 1,564 pairs involving a newly reviewed frame across the reserve and that training export. The sole candidate showed different fixed landmarks on visual inspection. The earlier driveway exclusion and repeated-bridge exclusion still apply. This screen covers the available frames and preserves the existing limit on route-level independence.

Only the original 13-frame pilot has detector predictions. The other 41 frames include 36 that meet the coverage rules and remain available for the first model evaluation using their frozen annotations. Raw images, detailed boxes and review records stay local.

| Local artifact | SHA-256 |
| --- | --- |
| `blind_final_manifest.json` | `898cf43818f38f46f5c713c3e0c78a2b1c5afbfceec096c253aa5b11b3d7985c` |
| `blind_final_reviews.json` | `f115e368cda853b73aea2907815cf59023cc77ebd58ea8105b1992e249ea59c9` |
| `reviewed_reserve_manifest.json` | `d87ea9a0237140634ab6cba34784eb464aa3ec864298837784313f6b87fa6f08` |
| `reviewed_reserve_annotations.json` | `282769f4a02056b41e75674a5d2a155b7bb03ba9706e404982f0476a2747276a` |

The review files passed the existing reserve scorer's label and geometry validation. All 190 source tests passed.
