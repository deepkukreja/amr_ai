# Matching an obstruction to the camera

Robot Buildworks has demonstrated a stop and a detour around unclassified objects in Gazebo. A separate RGB-D replay could crop around a manually selected measured point. It also showed the remaining problem. A point on a nearby, unrelated surface could pass the depth check. On six paired indoor images, SmolVLM named one target in the full images and three in the crops. The next milestone is to find and retain the identity of the obstruction from range measurements, then verify which camera pixels belong to it. [Local experiments](unclassified-obstacles.md)

## What prior work contributes

| Work | What to implement or test here |
| --- | --- |
| **Detecting Unexpected Obstacles** combines stereo geometry with learned appearance and context for small road hazards. **Lost and Found** evaluates examples such as debris without requiring a named object class. | Evaluate whether a measured object affects the route even when its label is unknown. Include small, stationary and partly visible obstructions. The published experiments use automotive stereo. [Fusion paper](https://arxiv.org/abs/1612.06573) · [Lost and Found paper](https://arxiv.org/abs/1609.04653) |
| **Depth Clustering** groups sparse 3D range returns, and **Verifiable Obstacle Detection** analyzes when its ground-removal stage can separate objects from the surface under specified conditions. The public implementation is a catkin package originally targeted at spinning LiDAR. | Start with spatially adjacent measured returns for each fresh observation. Test floor slope, minimum visible size and scan coverage on the intended sensor configuration. Use scan-segment grouping for a planar scanner and 3D grouping when the sensor provides height. [Clustering paper](https://www.ipb.uni-bonn.de/pdfs/bogoslavskyi16iros.pdf) · [Code](https://github.com/PRBonn/depth_clustering) · [Detectability analysis](https://arxiv.org/abs/2208.14403) |
| **Autoware ROI cluster fusion** projects groups of LiDAR points into images and matches the projected regions with detections. **AB3DMOT** illustrates motion prediction and assignment over consecutive 3D observations. | Project a tracked group of returns into the chosen camera at acquisition time. Keep a stable track ID and compare supported pixels, depth and competing regions before using a label. Start with gated position and extent matching across frames. Consider velocity prediction and one-to-one assignment if crossing tracks expose ID swaps. [Autoware reference implementation](https://github.com/autowarefoundation/autoware-documentation/blob/main/docs/design/autoware-architecture-v1/components/perception/reference_implementation.md) · [AB3DMOT paper](https://arxiv.org/abs/2008.08063) |
| **The Best of Both Modes** uses depth to seed unknown-object masks and RGB to refine them in tabletop scenes. **SAM 2** accepts visual prompts and produces masks for images and video. | Compare the projected extent with a SAM 2.1 Tiny mask prompted by the measured region in offline replay. Score mask leakage into adjacent objects and background. Verify the mask against measured depth before using it. The tabletop results and published SAM GPU timings describe their own evaluation setups. [Depth-first segmentation paper](https://proceedings.mlr.press/v100/xie20b.html) · [SAM 2 paper](https://arxiv.org/abs/2408.00714) · [Checkpoints and benchmark](https://github.com/facebookresearch/sam2#model-description) |
| **Grounding DINO** returns boxes and phrases for text prompts. **CODA** documents missed novel objects in road corner cases, including with the open-world detector evaluated in that study. | After validating association, compare Grounding DINO-T with the existing detector on the same tracked obstructions. Supply site terms such as handcart, construction debris or stacked cartons and retain an unknown state. Require visible support on the associated object and evaluate wrong labels and rejected proposals on different clips. [Grounding DINO paper](https://arxiv.org/html/2303.05499) · [Code and weights](https://github.com/IDEA-Research/GroundingDINO) · [CODA paper](https://arxiv.org/abs/2203.07724) |
| **ConceptGraphs** creates object records by combining 3D proximity and visual features across posed RGB-D views. Its published captioning step runs after it processes the sequence. | Borrow the idea of keeping several observations under one object ID. Consider a scene graph later for persistent site context and replay. The first operator feature only needs an event, its measured tracks and supporting images. [ConceptGraphs method](https://arxiv.org/html/2309.16650#S2) · [Code](https://github.com/concept-graphs/concept-graphs) |

## Proposed first implementation

```mermaid
flowchart LR
  A[Fresh range measurements] --> B[Local costmap and motion supervisor]
  A --> C[Group and track measured returns]
  D[Blockage event and relevant path] --> E[Select track or tracks affecting that path]
  C --> E
  E --> F[Project visible support into the matching camera]
  F --> G[Show marked camera frame]
  F -. after validation .-> H[Suggest a label for the marked object]
  H --> G
```

1. **Identify the blockage in recorded data.** Group fresh non-ground measurements in local odometry coordinates and compare them with the relevant route and robot footprint at the time of the interruption. Keep the route segment that was blocked even if the planner has already proposed a detour. Keep separate candidates if two objects genuinely contribute. Use the fresh measurements to corroborate occupied cells so costmap inflation and old measurements do not determine object extent.
2. **Track the measured surfaces.** Associate groups across consecutive samples by position, extent and motion continuity. Keep the event ID and track IDs explicit and preserve separate states for a current observation, occlusion and missing evidence. If two groups compete for the same association, show that ambiguity. Use simulator models and dataset annotations only when scoring the result.
3. **Choose a camera and show the evidence.** Use acquisition-time poses, calibrated extrinsics and intrinsics, and the declared clock and stream. Score each available view by fresh, visible projected support. Where aligned depth exists, reject points covered by nearer surfaces and require support from several returns. A planar scan or weak projection can still locate a blockage on the map while the camera supplies a full contextual image. Provide the full frame and a visible marker or outline when the association is supported.
4. **Evaluate a name only on supported evidence.** Try one grounded detector with a short vocabulary of plausible local objects. Attach an optional tentative name to the event, track, camera and acquisition time. Expire it when those references change or the evidence becomes stale. The local supervisor and planner own motion decisions. An operator sees the measured blockage even when its name is unknown.

When a person stands beside a vendor cart, the event should identify the cart's track if the cart occupies the blocked route. If both enter the route, the operator should see both candidates. Each suggestion belongs to the track its image evidence supports.

## Benchmark and build order

**First milestone: report which measured object caused the recorded blockage.** Start with the calibrated doorway replay and its independent Gazebo model poses. Add a held-out two-object case with a crossing person beside one static obstruction, a nearer distractor, a camera gap, and a replan while the first obstacle remains visible. Use store RGB-D data to test projection, clutter and occlusion with real imagery. The store recording needs independently annotated targets and path regions before it supports a route-blockage score. [Doorway capture and verifier](doorway-replay.md) · [THUD++ dataset](https://zenodo.org/records/18459791)

For each event compare the current point-only baseline with the geometry track. Count correctly matched, wrong, ambiguous and unavailable events together. Also count track ID swaps and report how quickly usable evidence appears. Compare wrong associations at similar coverage, so simply rejecting more cases cannot win. Fixture checks should exercise correct associations where evidence is present, abstention for the prepared ambiguous cases, and loss of the camera without loss of the range-derived event.

### First replay results

The read-only observer groups measured returns, tests their overlap with the path and assigns group IDs across frames. It stores the path at event onset, so a replacement path cannot redirect an existing marker to a new object. It rejects competing associations and only projects a single supported group into an exact-stamp camera frame. Nearer LiDAR returns in the same image cells can suppress a projected marker. The box in the image encloses measured support, which can cover only part of the visible object.

| Replay | Observed result |
| --- | --- |
| Recorded Gazebo doorway, 120 samples | The actor matched in all 6 unambiguous crossing samples and kept one track ID. The seventh marker was in the scoring boundary band. All 7 projected markers overlapped the visible jacket. The other 113 samples had no match, including 3 temporarily unavailable samples after loss of the tracked obstruction. |
| Scripted range fixture, 13 samples | The static obstruction matched in all 6 single-blocker samples, with one event and track ID across the scripted replan. The observer reported ambiguity in 5 samples while two objects blocked the original route, unavailability in 1 range dropout and no observed blocker in the approach sample. Camera dropout and staleness removed the marker while the range track remained. |

The nearest-return comparison selects a point only on reference blockage samples. It selected the crossing actor in 6 of 6 doorway samples and the closer off-path distractor in all 6 single-blocker fixture samples. These cases exercise a known failure mode. They provide no estimate of its frequency in the field. The replay uses a 0.45 m path radius, a flat-ground height filter and a fixture-specific calibrated camera model.

```sh
bench=perception-console/benchmarks
python -B -m unittest discover -s "$bench" -p test_obstruction_tracks.py
python -B "$bench/check_obstruction_replay.py" "$DOORWAY_CAPTURE" "$OUTPUT_DIR"
```

Use the doorway capture directory containing `replay.json` and `fixture-truth.json`. The scorer reads the simulator actor poses after the observer has produced its results. It writes a local report and marked camera contact sheet. The scripted case supplies range points and camera metadata, with no rendered camera pixels. The replacement route and sensor gaps are test inputs. [Association runner](../benchmarks/check_obstruction_replay.py)

**Second milestone: show a useful hint.** Reuse the same events to compare the marked full frame, the geometry crop or mask, and the marked frame with a tentative Grounding DINO label. Use different clips to tune thresholds and assess results. Measure wrong labels, abstention, time to a correct operator decision and regressions with stale or deliberately swapped inputs. Keep full images available for context. Measure on the intended compute before any live use.

### Offline grounded-label comparison

The offline comparison uses the top text-guided detection in the full image, then tests which detection can be attached to the measured obstruction. A second gate tests whether a SAM 2.1 Tiny mask supports the same box. The mask is prompted by measured pixels and receives no label text. The label packet must match the session, clock, event, track, camera, acquisition stamp and original image digest. A suggestion needs a box that contains at least 65% of the projected point pixels. The optional mask must cover those measured points and overlap the box. Near-tied suggestions for different labels remain ambiguous.

The frozen set has two tracked frames from a separate run of the Gazebo doorway, six hand-seeded registered RGB-D frames from THUD++ Store Capture 1, and five image-only controls from the earlier stills pilot. The images with a vendor cart or construction material have no registered ranging data. Those images exercise the visual vocabulary and should yield no attached hint. For scoring, a target hit requires the expected coarse label and at least 0.20 box overlap by intersection over union with the reference region. Store labels and regions were reviewed before inference. Repeated scenes and the two frames of one simulated actor limit conclusions to this pilot.

```sh
bench=perception-console/benchmarks
python -B -m unittest discover -s "$bench" -p test_grounded_labels.py
python -B "$bench/check_grounded_labels.py" "$DOORWAY_PASS_3" "$THUD_RGBD_ZIP" \
  "$PILOT_PHOTOS" "$DINO_SNAPSHOT" "$OUTPUT_DIR" --sam "$SAM_SNAPSHOT"
```

Use the original image inputs from the previous pilot and the pinned snapshots below. The benchmark checks the photo and model hashes. It runs on CPU in the existing Transformers environment and writes detections, outcomes and local marked evidence frames. The label decision stays in replay. [Grounding DINO-T snapshot](https://huggingface.co/IDEA-Research/grounding-dino-tiny/tree/a2bb814dd30d776dcf7e30523b00659f4f141c71) · [SAM 2.1 Tiny snapshot](https://huggingface.co/facebook/sam2.1-hiera-tiny/tree/de431c4043854a71d8101e17995dfe596bf101a5)

| Method on the eight frames with measured support | Correct target and label | Other or unusable suggestion | Withheld |
| --- | ---: | ---: | ---: |
| Top full-image detection | 2 | 6 | 0 |
| Measured-point gate | 2 | 2 | 4 |
| Measured-point and SAM mask gate | 2 | 2 | 4 |

Both gates retained the two correct real-store pedestrian labels and withheld the other four store suggestions. Both accepted a cart label on the tracked simulated pedestrian in each Gazebo frame. The boxes and masks were placed on the visible actor. The semantic error survived spatial agreement. Among the five image-only controls, a compatible cart proposal overlapped the annotated target in one of the two vendor photos. Neither construction photo had a matching label and region. The covered-camera control produced a box proposal. All five controls stayed unavailable for attachment because they had no measured support. The runner rejected stale and swapped-track packets for all eight supported cases.

The benchmark ran on the Ryzen 7 7840HS with four PyTorch CPU threads and Transformers 5.17.0. Median Grounding DINO inference and postprocessing were 10.30 s over 13 frames. SAM added a median of 4.45 s over 8 frames, with 15.62 s median for the combined inference on those 8 frames. Transformers issued a checkpoint-type warning when loading the SAM video checkpoint into the image model. The image predictor completed all eight masks.

Use the tracked obstruction and its marked camera frame as the operator evidence. Keep these semantic models in offline evaluation. Further candidates should be scored on different events with real imagery and synchronized range data for unfamiliar obstructions. Matching the right object in the image is one check. Naming it accurately, returning promptly and helping an operator make a correct decision are further checks.

### Outdoor camera-only comparison

The outdoor review uses eight camera and LiDAR frame pairs from seven A2D2 driving sequences. Each case pins the original RGB image, camera timestamp JSON, registered LiDAR file and semantic annotation by SHA-256. The loader uses the source-projected pixel coordinates and requires the same front camera channel. It searches near a manually selected seed for three distinct return pixels in a local 0.70 m neighborhood. Each used return must be within 100 ms of the frame stamp. These are selected still frames from an automotive recording. A marked object may sit beside the lane, and the recording supplies neither an AMR obstruction event nor an AMR path. [Audi dataset and terms](https://a2d2-dataset.github.io/) · [Sensor paper](https://arxiv.org/abs/2004.06320)

Camera-only review notes were frozen with the selection before running Grounding DINO. The reference semantic region is used to score the selected range points and label, and stays outside detector inference. The review compares the same full camera frame and measured marker with a version that adds a tentative name. A qualified case has at least 65% of its selected return pixels on the annotated component. A correct hint also requires the expected coarse label and a detection box with at least 0.20 IoU against the reference box. The reference regions include the publisher's broad `Obstacles / trash` and `Road blocks` labels.

```sh
bench=perception-console/benchmarks
python -B -m unittest discover -s "$bench" -p test_real_obstruction_review.py
python -B "$bench/real_obstruction_review.py" "$bench/a2d2-obstruction-cases.json" \
  "$A2D2_INPUT_DIR" "$OUTPUT_DIR" --download --model "$DINO_SNAPSHOT"
```

The optional download retrieves only the pinned originals. The optional model argument runs the already verified Grounding DINO-T snapshot on CPU with one fixed outdoor vocabulary. The local output contains the independent comparison sheets and per-case measurement evidence. Source images and annotated views stay local.

| Outdoor result | Observed count |
| --- | ---: |
| Reference-supported marked objects | 3/8 |
| Measured marker with weak agreement on the selected object | 3/8 |
| No nearby return for the selected region | 2/8 |
| Model suggestions attached | 2/8 |
| Attached suggestions meeting the target and name criteria | 0/8 |

The camera-only notes identify all three qualified waste receptacles. The model added the broader term “container” to the industrial waste receptacle and withheld names for the other two. It also suggested “person” near the distant roadside item. Only a third of the measured pixels there hit the reference region, so that suggestion could describe a neighbor. A concrete-divider image had a plausible raw barrier proposal, and the lack of nearby range evidence prevented attachment. The roadwork base plates had 55% agreement with the selected region because the measured group included nearby surfaces.

The median detector time was 9.44 s on the test laptop's four-thread CPU configuration. A timed comparison with operators remains unmeasured. The camera-only descriptions are the case selector's review. The present data supports work on associating the same surface across consecutive observations and withholding a marker when several surfaces compete. Indian vendor carts and loose construction debris still need suitable recorded range and camera examples.

### Confirming a marker across consecutive frames

The replay now confirms a camera marker only after three consecutive observations of the same source and target. A missing frame, missing pose, incompatible measurement or changed track resets the confirmation. The displayed points come from the latest acquisition. For a stationary surface in the recorded store, a manually seeded depth patch is registered into the dataset world. Each frame projects that patch back into the current view. The current range must agree within 12 cm on at least 65% of the projected pixels, with at least 12 samples. Nearer depth on 35% or more of the projected pixels marks the older surface as occluded. These thresholds are replay settings.

| Replay case | Observed result |
| --- | --- |
| Shelf during an approach, frames 94–107 | The surface agreed in 13 frames. Eleven displayed a confirmed marker. The last frame lost enough of the projected patch to withhold it. |
| Shelf with a foreground pedestrian, frames 207–223 | Four frames confirmed before the occlusion. The marker was withheld on all three frames where the publisher's person mask covered most of the projected shelf patch. A baseline using any valid depth would have displayed a marker in two of those three frames. |
| Carton stack during a turn, frames 231–242 | Four frames agreed with the stationary patch, and two confirmed. Agreement dropped, then the patch left the view. The marker was withheld for the rest of the window. |
| Moving person in recorded Gazebo | Five of seven supported projections confirmed. The first appeared 400 ms after the first supported projection at the replay's 5 Hz camera rate. |

In the recorded shelf sequence, an injected missing depth frame removed a confirmed marker. It took three fresh samples to regain confirmation. An injected missing pose removed the recovered marker again. In the scripted replan, the range-derived obstruction stayed matched during camera loss, and isolated camera returns never accumulated enough support for a marker. The delay and lower coverage are the trade-off for confirmation in the operator image. Navigation's stop/replan logic is exercised by the separate guarded Gazebo benchmark.

```sh
bench=perception-console/benchmarks
python -B -m unittest discover -s "$bench" -p test_temporal_obstruction.py
python -B "$bench/check_temporal_obstruction.py" "$THUD_RGBD_ZIP" "$DOORWAY_CAPTURE" "$OUTPUT_DIR"
```

The scorer writes the consecutive-frame outcomes, injected fault states and marked camera review locally. The real store replay uses frame indices and publisher optical poses. The seeded patch method covers static surfaces and the moving-object trial uses the existing Gazebo range tracker. Automatic target selection and outdoor tracking still need separate evaluation. The selected A2D2 stills are too far apart to evaluate this gate at camera rate. [Store pose validation](foreground-depth-evaluation.md) · [Doorway recording](doorway-replay.md)

**Expand sensor and scene coverage after the replay baselines.** JRDB gives indoor and outdoor mobile-robot camera and LiDAR sequences for checking pedestrian tracking and calibration. IDD-3D provides camera and LiDAR for Indian road scenes. First inspect a permitted subset for usable frame pairs and examples of vendor equipment or construction materials. Collect separate annotations when those objects lack labels. Each source has its own sensor height and field of view, so validate low and overhanging obstacles on the intended AMR. [JRDB dataset](https://jrdb.erc.monash.edu.au/dataset/) · [IDD-3D dataset and paper](https://idd3d.github.io/)
