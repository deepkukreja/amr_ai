# Indian-road perception roadmap and checkpoint decisions

3 December 2026

Keep the pretrained COCO model for broad person, motorcycle, car, truck, cattle, dog and cat coverage. Keep both existing Indian-road checkpoints as rider references. Treat BDD100K and the new Indian replay checkpoints as research candidates. They have complementary strengths and lose detections on different road samples.

## First comparison on the reviewed reserve

Four pinned checkpoints ran at 960 px, confidence 0.25 and NMS IoU 0.70. One-to-one matches use IoU 0.50 and the existing class-specific ignore rules. The initial 13-image pilot was excluded. The remaining 41 clips contain 36 scorable frames. The results are diagnostics for this single-review, clip-separated sample.

| Model | Human location | Pedestrian identity | Rider identity | Bicycle | Motorcycle |
| --- | ---: | ---: | ---: | ---: | ---: |
| General COCO | 40/54, 18 extras | — | — | 0/1, 6 extras | 28/43, 11 extras |
| Indian-road reference | 33/54, 17 extras | 11/22, 6 extras | 20/32, 13 extras | — | — |
| Indian-road candidate | 35/54, 26 extras | 13/22, 11 extras | 20/32, 17 extras | — | — |
| BDD100K pilot | 42/54, 24 extras | 11/22, 13 extras | 27/32, 15 extras | 0/1, 10 extras | 12/43, 5 extras |

A cell shows matched boxes and unmatched predictions after ignore masking. Human location combines the pedestrian and rider boxes. Strict identity needs the rider or pedestrian class to match. The BDD pilot's seven extra rider matches all came from objects at least 10% of the frame height. Both Indian-road candidate and BDD matched 8 of 11 smaller riders. Only three rider boxes came from dusk or night. A 5,000-replicate paired bootstrap by clip put the BDD pilot's rider-recall advantage on this sample at +4 to +35 percentage points. The first-use sample now serves as a fixed historical benchmark. Future model and threshold selection should use development data.

```bash
.venv/bin/python -m scripts.evaluation.evaluate_road_reserve \
  --output results/local/road_reserve_first_comparison_reproduction
```

The runner verifies the annotation, pilot and checkpoint fingerprints. Raw predictions and review data stay local.

## Vehicles and animals

Scanned 21,989 per-frame records in 22 cached Third Eye Labs archives, excluding the known reserve clip IDs and the verified linked driveway clip. The publisher's machine labels nominated 134 clips for possible animals and 204 for both cars and trucks. One pair of candidate images had identical bytes under different clip IDs. The intake now represents it once. Many highly ranked night proposals showed glare or other non-animal content. A daylight pass over 24 animal candidates supplied clearer bovine examples. These were source-based discovery passes with manual review, separate from the scored road reserve. [Third Eye Labs source data and label notes](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/blob/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/README.md)

| Label | Indian-road checked positives matched | Open Images test subset matched (extras) |
| --- | ---: | ---: |
| Car | 27/27 | 44/58 (35) |
| Truck | 14/14 | 10/14 (5) |
| Cattle or similar bovine | 13/13 | 9/9 (0) |
| Dog | Pending road examples | 9/9 (7) |
| Cat | Pending road examples | 8/9 (2) |

The Indian samples include 13 vehicle frames and five bovine frames. These were selected for recognizable positives and reviewed before scoring COCO, which makes the numbers a coverage check for those instances. Precision, dark-road animal recall, cattle species distinction and road-scene dog and cat accuracy need separate evidence. The Open Images numbers use its verified image-class coverage and come from a small targeted still-image sample. Unverified image classes provide neither negatives nor false-positive evidence. [Open Images evaluation protocol](https://storage.googleapis.com/openimages/web/evaluation.html)

The Delhi NCR benchmark card describes independently double-reviewed car, truck, rider and coarse animal boxes. A direct anonymous fetch of its development annotation returned HTTP 401. The first three licensed Wikimedia stills selected for Indian dog and cat checks returned HTTP 429 on download. The downloaded road archives and verified Open Images stills support the checks above. The IDD releases provide another route to Indian vehicle and two-wheeler data once access and permitted use are confirmed. [Third Eye Labs benchmark](https://huggingface.co/datasets/thirdeyelabs/indian-road-benchmark) · [IIIT Hyderabad IDD datasets](https://indiadrivingdata.org/)

The laptop Vision Lab now offers **Vehicles & animals · pretrained COCO** as an optional profile. It enables car, truck, bus, bicycle, motorcycle, cow, dog and cat at confidence 0.25. The same upload API returned valid matched boxes for each requested class on reviewed examples. The dog and cat inputs came from public stills. An invalid upload returned HTTP 400 and a subsequent valid upload succeeded. The normal default is the general people profile.

## Research training and selection

The replay experiment starts from the retained BDD100K four-class checkpoint. It uses 272 BDD training frames plus 26 reviewed Indian frames, with the original 56 BDD tuning frames. It keeps 84 BDD evaluation frames, all 54 reserve frames, the 104-frame Indian development comparison, and the 225 reviewed independent Indian frames outside training. The image and label bytes were hash-checked, and the loader found zero corrupt inputs. The smoke batch showed correctly separated rider and motorcycle boxes on a cropped Indian frame.

Both training trials use four epochs, batch four, AdamW at learning rate 0.0004, ten initial frozen layers, seed 20261203 and FP32. They use the same data manifest, four-class order and initial checkpoint. The second trial varies only training resolution to check sensitivity to the 640 px setting. All candidate comparisons use 960 px inference, confidence 0.25 and 0.50 matching IoU.

| Checkpoint | Indian riders | Indian pedestrians | BDD motorcycles | BDD bicycles |
| --- | ---: | ---: | ---: | ---: |
| Retained BDD baseline | 27/109, 58 extras | 42/112, 79 extras | 6/34, 8 extras | 17/45, 17 extras |
| 640 px replay | 19/109, 67 extras | 38/112, 71 extras | 11/34, 6 extras | 17/45, 9 extras |
| 960 px replay | 24/109, 58 extras | 40/112, 76 extras | 11/34, 3 extras | 20/45, 14 extras |

The 960 px control recovered five rider matches and eliminated nine unmatched rider predictions compared with 640 px training. Both replay models still trailed their starting checkpoint on Indian-road rider and pedestrian recall. Both improved BDD motorcycle matches. Keep both runs as research evidence and retain the existing profiles.

The 104-frame Indian comparison has complete rider and pedestrian coverage under its legacy convention. The bicycle and motorcycle comparison uses US BDD frames. The Indian two-wheeler evidence comes from the separate reserve above. The tuned research checkpoint is selected using the BDD tuning split. Per-image predictions and training artifacts stay local. See the [aggregate results](../results/research/20261203/indian_road_perception_v1.json) for checkpoint hashes, per-class scores and training settings.

## What to do next

1. **Prioritize small riders, crowded pedestrians and two-wheelers in India.** Expand reviewed training from whole clips. Start with distant mounted riders, adjacent pedestrians as hard negatives, passenger occlusion, and more dusk and night examples. Give a visible rider and their bike separate boxes. Review uncertain crops against their original full frame and keep all derivatives from a clip on its assigned side.
2. **Build a complete Indian car and truck evaluation.** Sample new clips irrespective of detector output and annotate every visible target in the scored region. Include small freight trucks, full-sized lorries, parked cars, heavy occlusion, rain and night. Keep auto-rickshaws, buses and other ambiguous shapes explicitly labeled or masked. Score the general baseline before deciding whether an Indian vehicle fine-tune is useful. Use BDD labels as a secondary vehicle source with its separate license and US-road context. [BDD100K detection labels](https://github.com/bdd100k/bdd100k/blob/master/doc/source/format.rst)
3. **Collect separate cattle, dog and cat labels.** Use archive animal proposals only to locate candidate clips, then review species independently. Label cattle, dog and cat where visible. Where the type is unclear, keep a coarse or ignored animal label for review. Prioritize small animals near the curb, crossing animals, glare and other confusing examples. Open Images can add category variety with its image-level coverage and license metadata. Reserve new Indian road clips for testing the domain. [Open Images downloads](https://storage.googleapis.com/openimages/web/download_v7.html)
4. **Require paired evidence before a model change.** Freeze annotations and operating settings before opening a new evaluation cohort. Use matched recall and unmatched predictions per frame by class, object size and lighting, with the sample sizes and independent review agreement visible. Keep the broader COCO checkpoint as a regression control for vehicles, animals and people. Try a joint model once the chosen sources support complete target labels or a proven partial-label loss. A successful software evaluation would still leave physical AMR validation open.

## First car and truck diagnostic with false-alarm counts

4 December 2026

The Vision Lab browser smoke test rendered one bus with **Vehicles & animals** and four people with **General people** on the same bundled sample. Both flows completed without browser console warnings or errors.

The new Indian-road diagnostic samples one middle frame per source clip from 60 eligible clips in the pinned publisher archives. The fixed-seed sample includes eight daytime, five night and three dusk frames. Sampling used lighting metadata before detector inference. All 16 images passed a check against 14,931 distinct image hashes from recorded training inputs, previous road cohorts and the earlier vehicle and animal intake. Known prior clip IDs were excluded. Route-level separation remains unverified. [Publisher data](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/blob/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/README.md)

The first visual review and overlay check froze the 16 reviews before inference. The annotations cover visible passenger cars, SUVs, and freight trucks at least 6% of the frame height. Distinguishable auto-rickshaws and other vehicle types provide negative examples for both target labels. Nineteen local ignore regions mark glare, ambiguous shapes, and dense overlap. Unmatched detections count only if they meet the height floor and less than half their area overlaps every applicable ignore region.

| Lighting | Scored frames | Car matches | Extra car boxes | Truck matches | Extra truck boxes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Daytime | 8 | 26/32 | 4 | 6/6 | 10 |
| Night | 5 | 6/6 | 1 | No positive examples | 0 |
| Dusk | 3 | 5/5 | 1 | 1/2 | 0 |
| Total | 16 | 37/43 | 6 | 7/8 | 10 |

The Vision Lab COCO checkpoint ran at 960 px, confidence 0.25 and NMS IoU 0.70. Matches use a one-to-one IoU 0.50 rule. Four extra truck boxes covered auto-rickshaws and four covered passenger cars. The remaining two overlapped partly visible or merged vehicles. The missed truck's cargo body was visible above a foreground car. Observed truck precision was 7 of 17. Night truck recall remains unmeasured.

A post hoc check kept the higher-confidence label when a car and truck overlapped at IoU 0.65 or higher. It reduced extra truck boxes from ten to eight and extra car boxes from six to five while preserving all baseline matches on this sample. The Vision Lab keeps its existing settings. The next training intake should distinguish freight trucks, auto-rickshaws and passenger SUVs, include more after-dark trucks, and hold out new clips for comparison.

```bash
.venv/bin/python -m scripts.evaluation.evaluate_road_vehicle_frames \
  --dataset datasets/indian_road_vehicle_blind_v1 \
  --output results/local/indian_road_vehicle_blind_reproduction
```

All four previous rider and pedestrian reserve scores, including lighting breakdowns, reproduced exactly using the shared scorer. All 195 source tests passed. [Aggregate vehicle results](../results/research/20261204/indian_road_vehicle_blind_v1.json)

## Truck false-alarm training pilot

4 December 2026

Fit a three-class linear classifier over 512 frozen YOLO26s features from reviewed Indian-road crops. The input crop is resized and letterboxed to 256 px for embedding. The reviewed classes are freight truck, passenger car or SUV, and passenger auto-rickshaw. A classifier score can veto a truck box when the top crop label is car or auto-rickshaw. The detector provides all original boxes and scores. The candidate is evaluated offline.

One frame per source clip and exact image hashes separate the fitting, tuning, crop comparison and 16-frame development diagnostic. The first intake screened 87 publisher proposals and accepted 71 crops after visual review. The fit used 14 auto-rickshaws, 17 cars and 11 trucks. The 14 tuning crops selected 0.65 as the cutoff, preserving all four reviewed trucks. The 15 held-out crops gave 14 correct class assignments. One truck crop scored highest as car with a score below the veto cutoff. All ten held-out passenger car and auto-rickshaw crops qualified for the veto.

| Review | Confirmed trucks | Baseline matches | Candidate matches | Baseline extras | Candidate extras |
| --- | ---: | ---: | ---: | ---: | ---: |
| 16-frame road development diagnostic | 8 | 7 | 7 | 10 | 6 |
| Night positives in one held-out crop clip | 2 | 2 | 2 | — | — |
| Previously reviewed night positives in two separate clips | 3 | 3 | 3 | — | — |

The development diagnostic informed the choice of error to target. The gate preserved its car counts at 37 matches out of 43 and six extras. CPU and GPU runs gave identical crop classifications, veto counts and paired detection metrics. Night scoring covers selected positives. The second archive search screened 84 frames from 12 additional clips whose publisher metadata said night. Its nine truck nominations yielded no confirmed freight truck. Some clips contain underpasses classified as night. Five confirmed trucks across three clips support a limited retention check. Reliable estimates for nighttime recall and false alarms require more independently selected and fully annotated clips.

The filter remains a research candidate. The next vehicle decision should use a new full-frame comparison across distinct routes and lighting, with small freight trucks, SUVs, passenger and cargo three-wheelers, buses and occlusions. Review target boxes and ignore regions before scoring either system. Keep cattle, dog and cat coverage on its own road test, alongside the existing people and two-wheeler regression evidence.

Run with the local reviewed datasets and cached baseline predictions:

```bash
.venv/bin/python -m scripts.training.run_truck_confusion_pilot \
  --crops datasets/indian_vehicle_confusion_intake_v1 \
  --night datasets/indian_vehicle_night_prior_review_v1 \
  --vehicle-review datasets/indian_road_vehicle_blind_v1 \
  --vehicle-baseline results/local/indian_road_vehicle_blind_v1 \
  --output results/local/truck_confusion_pilot_reproduction
```

The local crop manifest maps image paths to image SHA-256, clip ID, lighting and split role. Its review maps image SHA-256 to a verified class and normalized corner box. Optional additional truck boxes record more positives in the same night frame. The runner validates review geometry and image hashes, rejects shared clips and image hashes, and checks that the cached predictions reproduce the baseline. The fitted weights and source images stay local. [Aggregate pilot results](../results/research/20261204/truck_confusion_pilot_v1.json)


## Frozen truck filter on a fresh full-frame holdout

4 December 2026

The comparison reuses the fitted head and its 0.65 cutoff from the pilot. Neither system saw the review annotations while those settings were being chosen. Five new archives from the pinned Third Eye Labs release supplied 21 images from 21 clip IDs. The label-blind sample uses a fixed seed and each selected clip's middle available frame. It covers six night, six daytime and four dusk frames based on publisher metadata. The separate five-frame night challenge uses persistent publisher truck proposals to locate potential positives. Archive selection favored night-truck coverage, so neither sample estimates prevalence across Indian roads. [Publisher dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/blob/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/README.md)

The review froze 42 car boxes and 15 freight truck boxes plus 30 local ignore regions before either candidate ran. The review covered visible cars, SUVs and four-wheel freight vehicles at least 6% of image height throughout each frame. Auto-rickshaws, cargo three-wheelers, buses and tractors count as other vehicles. Every image and clip is distinct from the crop pilot and the excluded earlier evaluations. The image hash check included 15,025 known training and development images. GPS traces were available for 16 of 21 clips. A proximity check found one new frame on a possible shared route with the pilot. Omitting that frame produced the same truck match and extra counts. Review was performed once and checked against rendered overlays. Route separation for clips without GPS and independence across complete journeys remain unverified.

| Full-frame sample | Freight trucks | Baseline matches | Filter matches | Baseline extras | Filter extras |
| --- | ---: | ---: | ---: | ---: | ---: |
| Label-blind, 16 clips | 7 | 4 | 3 | 14 | 6 |
| Night truck challenge, 5 clips | 8 | 8 | 8 | 3 | 2 |

Both systems matched both night trucks in the label-blind sample and all eight in the night challenge. Car scores were identical. The label-blind sample matched 31 of 36 cars with seven extra car boxes. The night challenge matched five of six cars with zero extra car boxes. CPU and GPU yielded identical scores by class, sample and lighting.

The filter suppressed a matched green freight truck partially hidden by a passenger auto-rickshaw at dusk. The same image contained a second truck box on the auto-rickshaw that the filter correctly removed. This shows how a crop containing two overlapping vehicles can confuse a classifier trained to choose one label. Keep the filter offline. Collect and review truck boxes partly covered by three-wheelers, small freight trucks, and detector-generated look-alike crops for the next fit. Use a new holdout before deciding whether a replacement preserves truck recall. Preserve this dataset as a regression case. [Aggregate holdout results](../results/research/20261204/indian_vehicle_gate_holdout_v1.json)

```bash
.venv/bin/python -m scripts.evaluation.evaluate_road_vehicle_frames \
  --dataset datasets/indian_vehicle_gate_reserve_v1 \
  --output results/local/indian_vehicle_gate_baseline_reproduction

.venv/bin/python -m scripts.evaluation.evaluate_truck_gate \
  --dataset datasets/indian_vehicle_gate_reserve_v1 \
  --baseline results/local/indian_vehicle_gate_baseline_reproduction \
  --pilot results/local/truck_confusion_pilot_20261204 \
  --pilot-manifest datasets/indian_vehicle_confusion_intake_v1/manifest.json \
  --output results/local/indian_vehicle_gate_holdout_reproduction
```


## Truck-presence guard for overlapping vehicles

4 December 2026

The crop that caused the recall loss contained both an auto-rickshaw and part of a freight truck. This follow-up adds a binary classifier that can preserve the base detector's truck box when freight is visible in the crop, even when the original three-way classifier prefers another vehicle. It uses the same frozen YOLO26s features. The detector still generates all boxes.

The proposal search used 31 local publisher shards and excluded all clips from the clean crop pilot and both full-frame vehicle tests. Of 64 crop proposals, 37 passed visual review. Nine crop positives included freight trucks alongside auto-rickshaws, 13 included freight trucks alongside other traffic, and five showed a freight truck that weak labels also nominated as another vehicle. Ten crops showed cars or a cargo three-wheeler without a confirmed freight truck. Thirty-six accepted crops were daytime and one was dusk. Source clip IDs and image hashes were disjoint from the clean crops and frozen 21-frame road regression. [Publisher dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/blob/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/README.md)

The presence head fit 42 earlier clean crops and 21 newly reviewed crops. The tuning set combined 14 earlier and eight new crops. It selected 0.30 as the maximum presence score to permit a veto, out of the five fixed thresholds from 0.10 to 0.50. It preserved all ten tuning truck crops and removed 11 of 12 tuning look-alikes, matching the original gate on those crops. Six new truck crops and two new look-alikes were held out from the fit and threshold selection. The original and guarded filters both preserved all six and vetoed both look-alikes.

| Previously frozen sample | Baseline truck matches / extras | Original gate matches / extras | Guarded gate matches / extras |
| --- | ---: | ---: | ---: |
| Label-blind set, seven freight trucks | 4 / 14 | 3 / 6 | 3 / 10 |
| Night challenge, eight freight trucks | 8 / 3 | 8 / 2 | 8 / 3 |

The guard still suppressed the partially occluded dusk truck. Its presence score was 0.043. Three of the nine false alerts removed by the original gate received even lower presence scores. That overlap limits what a threshold change could achieve on this regression set. CPU and GPU gave identical tuning and regression outcomes. This is a research result and runtime continues to use the baseline. The next fit needs annotated visible truck regions inside real detector boxes that span both a truck and a dominant foreground object, with more dusk and night scenes. Use fresh clips for the release comparison. [Aggregate presence-pilot results](../results/research/20261204/indian_truck_presence_pilot_v1.json)

```bash
.venv/bin/python -m scripts.training.run_truck_presence_pilot \
  --clean-crops datasets/indian_vehicle_confusion_intake_v1 \
  --overlap-crops datasets/indian_truck_overlap_intake_v1 \
  --pilot results/local/truck_confusion_pilot_20261204 \
  --dataset datasets/indian_vehicle_gate_reserve_v1 \
  --baseline results/local/indian_vehicle_gate_baseline_gpu \
  --prior-holdout results/local/indian_vehicle_gate_holdout_gpu \
  --output results/local/indian_truck_presence_reproduction
```


## Visible-region training and detector resolution comparison

4 December 2026

The regional pilot labels visible freight regions separately from foreground vehicles inside original COCO truck detections. It preserves source-clip roles from the preceding crop pilot. Review confirmed 33 detector boxes with 36 visible truck regions and 27 foreground or look-alike regions. Four new low-light archive clips yielded two verified dawn truck crops and one dusk truck crop. The night nomination contained road surface and was excluded. The three accepted boxes contributed six truck and three foreground regions, all assigned to training. These annotations use visible parts as supervision. Prior work on crowded pedestrians also separates visible regions from full boxes, under a different model and evaluation protocol. [Third Eye Labs data](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/blob/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/README.md) · [Visible-region detection research](https://openaccess.thecvf.com/content_CVPR_2020/html/Huang_NMS_by_Representative_Region_Towards_Crowded_Pedestrian_Detection_by_Proposal_CVPR_2020_paper.html)

The first fit used 42 clean training crops and 32 reviewed detector regions. The second added nine low-light regions. The regional head examines the original crop and four overlapping 60% side views. It permits the original veto only when the highest truck-presence score is at most the tuning-selected 0.55 cutoff. Both fits preserved the ten tuning truck detections and vetoed all 11 tuning look-alikes. Both retained all six held-out truck crops and vetoed both held-out look-alikes.

| 16-frame label-blind road regression | Truck matches out of 7 | Extra truck boxes |
| --- | ---: | ---: |
| Baseline detector | 4 | 14 |
| Original crop filter | 3 | 6 |
| Regional filter | 3 | 8 |
| Regional filter with dawn and dusk training regions | 3 | 7 |

Both regional filters still removed the freight truck partly hidden by an auto-rickshaw at dusk. Both matched all eight trucks in the five-frame enriched night challenge, with two extras. The CPU and GPU comparisons gave identical results.

A separate post hoc control repeated full-frame detection with the same checkpoint and confidence and NMS settings at 1280 and 1536 px. The 1280 px run improved truck recall on the newer 16-frame sample and reduced it on the earlier 16-frame development sample. Larger inputs also raised extra car counts. The baseline remains the runtime choice.

| Sample | Input | Truck matches / extras | Car matches / extras |
| --- | ---: | ---: | ---: |
| Newer label-blind road sample | 960 px | 4/7 · 14 | 31/36 · 7 |
| Newer label-blind road sample | 1280 px | 5/7 · 12 | 32/36 · 11 |
| Newer label-blind road sample | 1536 px | 4/7 · 11 | 36/36 · 13 |
| Earlier road development sample | 960 px | 7/8 · 10 | 37/43 · 6 |
| Earlier road development sample | 1280 px | 5/8 · 9 | 38/43 · 7 |

The regional experiments and resolution checks both point to evaluating the full-frame detector directly on additional occluded freight examples. The next detector fit needs complete frame annotations for truck, car and three-wheeler, including low-light traffic and overlap. The existing road samples serve as regression sets. Use new, separately annotated scenes for model selection evidence. [Aggregate regional and resolution results](../results/research/20261204/indian_truck_region_pilot_v1.json)

```bash
.venv/bin/python -m scripts.training.run_truck_region_pilot \
  --clean-crops datasets/indian_vehicle_confusion_intake_v1 \
  --regions datasets/indian_truck_detector_regions_v1 \
  --regions datasets/indian_truck_regional_night_intake_v1 \
  --pilot results/local/truck_confusion_pilot_20261204 \
  --dataset datasets/indian_vehicle_gate_reserve_v1 \
  --baseline results/local/indian_vehicle_gate_baseline_gpu \
  --prior-holdout results/local/indian_vehicle_gate_holdout_gpu \
  --output results/local/truck_region_reproduction

.venv/bin/python -m scripts.evaluation.evaluate_road_vehicle_frames \
  --dataset datasets/indian_vehicle_gate_reserve_v1 \
  --imgsz 1280 \
  --output results/local/truck_resolution_1280_reproduction
```


## First direct car, truck and three-wheeler detector

4 December 2026

Reviewed 35 full frames from the training and tuning intake, including all 17 low-light frames and 18 daylight frames sampled by source role and vehicle hint. Local annotations contain 114 cars, 22 freight trucks and 34 three-wheelers. The training exporter preserves complete frames when the review supports them. For frames with ambiguous areas it selects a verified rectangular view outside those areas. A partially clipped target must retain at least 45% of its reviewed box area and at least 6% of the original frame height. It excluded two frames without a safe view. The export checks clip IDs, original image hashes, and evaluation manifests before writing labels.

| Dataset split | Whole frames | Reviewed crops | Cars | Trucks | Three-wheelers |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 4 | 17 | 54 | 9 | 13 |
| Tuning | 4 | 8 | 26 | 6 | 12 |

The crop-heavy pilot fine-tuned YOLO26s for 16 epochs at 960 px with batch four, AdamW at 0.0007, and the first ten layers frozen. Class remapping reused the pretrained car and truck rows. The three-wheeler class was new. The best checkpoint scored 40.2% mAP50–95 on the tuning views, with zero AP for three-wheelers. The local weights, annotations, and predictions remain outside Git. [Ultralytics training configuration](https://docs.ultralytics.com/modes/train)

The separate 16-clip holdout was selected and reviewed before inference. It contains 43 cars, three trucks and six three-wheelers, with 20 local ambiguity regions. All evaluations used original full frames, 960 px, confidence 0.25, and 0.50 matching IoU. The pretrained baseline provides car and truck labels. The earlier regression samples provide complete car and truck coverage only.

| Road sample | Baseline cars matched / extras | Pilot cars matched / extras | Baseline trucks matched / extras | Pilot trucks matched / extras |
| --- | ---: | ---: | ---: | ---: |
| New holdout, 16 clips | 42/43 · 5 | 41/43 · 21 | 2/3 · 4 | 2/3 · 2 |
| Earlier full-frame regression, 21 clips | 36/42 · 7 | 41/42 · 27 | 12/15 · 17 | 10/15 · 6 |
| First vehicle diagnostic, 16 clips | 37/43 · 6 | 42/43 · 18 | 7/8 · 10 | 3/8 · 5 |

The pilot localized six of six held-out three-wheelers at IoU 0.50 when class was ignored. It labeled five as car and one as truck. A post hoc test using the older crop classifier and a cutoff of 0.90 selected on the original crop tuning set relabeled two baseline truck false alarms as confirmed three-wheelers, with zero extra three-wheeler boxes and the same car and truck matches. It relabeled zero pilot boxes. This control uses a small sample and supplies evidence for further three-wheeler work.

CPU and GPU produced the same match counts. CPU had one extra car prediction at confidence 0.25001 in the 21-clip regression. The new detector remains an offline candidate. The next training round needs a larger verified three-wheeler class with full scenes and a tuning split that can verify its classification independently. [Aggregate training and evaluation](../results/research/20261204/indian_vehicle_detector_pilot_v1.json)

```bash
.venv/bin/python -m scripts.data.build_vehicle_detector_pilot \
  --intake datasets/indian_road_vehicle_fullframe_queue_v1/intake.json \
  --reviews datasets/indian_road_vehicle_fullframe_queue_v1/reviews_partial.json \
  --holdout datasets/indian_road_fullframe_detector_holdout_intake_v1/intake.json \
  --holdout datasets/indian_vehicle_gate_reserve_v1/manifest.json \
  --holdout datasets/indian_road_vehicle_blind_v1/manifest.json \
  --output datasets/indian_road_vehicle_detector_reproduction

.venv/bin/python -m scripts.training.run_indian_vehicle_detector_pilot \
  --dataset datasets/indian_road_vehicle_detector_reproduction \
  --output results/local/indian_vehicle_detector_reproduction

.venv/bin/python -m scripts.evaluation.evaluate_indian_vehicle_detector_pilot \
  --dataset datasets/indian_road_fullframe_detector_holdout_intake_v1 \
  --dataset datasets/indian_vehicle_gate_reserve_v1 \
  --dataset datasets/indian_road_vehicle_blind_v1 \
  --fit-data datasets/indian_road_vehicle_detector_reproduction \
  --run results/local/indian_vehicle_detector_reproduction \
  --output results/local/indian_vehicle_detector_reproduction_eval
```


### Three-wheeler data expansion

The repeat fit used the same 16-epoch training settings and added ten daytime scenes with verified three-wheelers. The export grew from 21 to 30 training views and 12 to 13 tuning views. Training labels grew from 54 to 78 cars, nine to ten trucks and 13 to 31 three-wheelers. The candidate was selected on the expanded tuning split. That split contains one additional image, so tuning mAP is descriptive for each run.

| Frozen road sample | Label | Baseline matches / extras | First pilot matches / extras | Expanded pilot matches / extras |
| --- | --- | ---: | ---: | ---: |
| Newer 16 clips | Car | 42/43 · 5 | 41/43 · 21 | 31/43 · 2 |
| Newer 16 clips | Truck | 2/3 · 4 | 2/3 · 2 | 2/3 · 3 |
| Newer 16 clips | Three-wheeler | Unsupported | 0/6 · 0 | 4/6 · 3 |
| Earlier 21 clips | Truck | 12/15 · 17 | 10/15 · 6 | 10/15 · 7 |
| First 16 clips | Truck | 7/8 · 10 | 3/8 · 5 | 6/8 · 2 |

The expanded pilot matched two of two daytime and two of three dusk three-wheelers. It missed the only confirmed night three-wheeler and produced three night extras for that class. On the same frames it lost 11 car matches relative to the broad baseline. The COCO profile remains active. Further training needs verified three-wheeler and car examples from the same low-light scenes, plus a fresh benchmark for promotion. Both existing detector evaluations were repeated on unchanged reviews at confidence 0.25. [Expanded pilot results](../results/research/20261204/indian_vehicle_detector_3w_expansion_v1.json)

Repeat the direct detector commands using `reviews_candidate_v2.json` for export, a new output directory, and the same three evaluation manifests.


## Night car and three-wheeler data expansion

4 December 2026

The night extension screened 28 frames from the pinned archive. Eleven additional training and four tuning reviews were accepted. The normal ambiguity-free export retained ten new training views and four tuning views. All 43 images and labels from the previous fit stayed byte-identical. The expanded split contains 40 training and 17 tuning views. Training boxes grew from 78 to 90 cars, ten to 11 trucks, and 31 to 39 three-wheelers. The fit kept the same 16 epochs, initial YOLO26s checkpoint and 960 px operating settings. [Publisher data](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset/blob/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/README.md)

The new eight-clip night check used separate archives and was visually reviewed before inference. Six clips were drawn from car and three-wheeler proposals and two were sampled using only clip and lighting metadata. It contains ten cars and six three-wheelers, with all six three-wheelers concentrated in two clips. There were no confirmed freight trucks. Five holdout clips had GPS traces, with no route overlap flagged against the available training or tuning traces by the 150 m proximity check. The evaluation runner checks fit and holdout clip IDs and original image hashes for both learned candidates.

| Review | Class | COCO matches / extras | Previous three-class fit matches / extras | Night fit matches / extras |
| --- | --- | ---: | ---: | ---: |
| New eight-clip night check | Car | 10/10 · 5 | 9/10 · 1 | 9/10 · 0 |
| New eight-clip night check | Three-wheeler | Unsupported | 4/6 · 2 | 3/6 · 0 |
| Earlier 16-clip holdout | Car | 42/43 · 5 | 31/43 · 2 | 34/43 · 6 |
| Earlier 16-clip holdout | Truck | 2/3 · 4 | 2/3 · 3 | 1/3 · 0 |
| Earlier 16-clip holdout | Three-wheeler | Unsupported | 4/6 · 3 | 4/6 · 1 |
| 21-clip truck regression | Truck | 12/15 · 17 | 10/15 · 4 | 8/15 · 2 |
| First 16-clip vehicle diagnostic | Truck | 7/8 · 10 | 6/8 · 2 | 4/8 · 0 |

CPU and GPU agreed on every match count, with one fewer extra truck on CPU in the 21-clip regression. All three missed night three-wheelers lacked a matching box at IoU 0.50 even when class was ignored. Each of the three correctly labeled night three-wheelers overlapped a COCO car or truck prediction, so a system that combines the detectors would need to resolve overlapping labels. The night fit remains a research checkpoint. For the next comparison, keep the COCO car and truck detections as a regression control and measure three-wheeler localization and conflicts on more new night clips. [Aggregate night comparison](../results/research/20261204/indian_vehicle_detector_night_v1.json)

Use the existing export and fit commands with the merged local night intake and add the separate night check to the holdout manifests. The evaluator accepts the preceding sealed dataset and checkpoint through `--prior-fit-data` and `--prior-run`.

The follow-up evaluated a COCO crop classifier on 22 newly reviewed clips, with separate route and sequence checks for train, tuning and holdout. It found 11/19 three-wheelers but produced six target false positives and lost one daytime car match. COCO stays as the traffic reference. [Promotion decision and evidence](three_wheeler_promotion_20261206.md)
