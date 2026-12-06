# Unclassified obstacles and camera assistance

The robot uses measured free space and obstacles to decide where it can move. An optional small vision-language model can look at the camera image when the robot is held and describe what may be blocking it. The operator sees the scene description beside the robot's reported status and may use it to decide whether to wait, arrange clearance or assist.

The next replay milestone uses prior work on range clustering, tracking and image association to connect the measured obstruction to the right camera region. [Research and implementation plan](obstacle-association-research.md)

| Job | Input and output |
| --- | --- |
| Mark obstacles and plan | Registered LiDAR or depth updates the navigation costmap. Nav2 can propose a path around the blockage when the known free space fits the loaded footprint and turning envelope. |
| Stop and hold | Local protective logic handles crossing or close geometry independently of the planner. Sensor loss and unknown space retain their own states. Motion authority sits with the local supervisor and the applicable protective hardware. |
| Explain the scene | An optional model receives the event's time-aligned camera frame, with a wider view when helpful. It can suggest “possible vendor cart,” “stack of materials,” or “unable to identify.” The suggestion stays attached to that event and image. |

An occupation report can remain valid after its class label expires. The planner uses fresh geometric observations to confirm clearance. A suggested object name, a model timeout and a visually empty frame have no motion authority. A held robot requests operator assistance if it cannot establish an allowed detour.

For a measured warehouse or campus deployment, start with the existing detector for recurring objects and use the small model on unfamiliar, persistent obstructions. A street vendor beside a cart is a useful test because the camera may explain the cart while LiDAR and the local stop still account for activity around it. A low or overhanging material pile is a separate test of sensor coverage. [Nav2 obstacle layer](https://docs.nav2.org/jazzy/configuration_and_development/configuration_guide/core_servers/costmap_2d/costmap_plugins/obstacle/) · [Nav2 Collision Monitor](https://docs.nav2.org/jazzy/configuration_and_development/configuration_guide/core_servers/collision_monitor/configuring_collision_monitor_node/)

## Evaluate a small model on saved events

Compare a compact candidate such as [SmolVLM-256M-Instruct](https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct) with the existing detector and with the camera alone. Use held-out vendor, pallet, stacked materials, crossing and clear examples from the intended camera height. Include shadows, occlusion, glare and unfamiliar objects. Track correct and misleading explanations, the ability to abstain, time to result, memory and whether the operator can resolve the event faster. Inject wrong, stale and missing descriptions and check that the navigation outcome is identical.

The first integration should be read-only. A result contains an event ID, capture timestamp, source, model revision and either a short description or an unavailable state. Drop mismatched, late or malformed results. Bench the model on the intended compute budget before running it alongside navigation.

### Offline CPU pilot

The [runner](../benchmarks/benchmark_obstacle_advice.py) tested the same [11 stills](../benchmarks/obstacle-advice-cases.json) with the general YOLO26s detector and a pinned [SmolVLM-256M-Instruct snapshot](https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct/tree/d039ab0d4b9311b617e8ffec1d06c8464364aeb3). Two cases each feature a vendor cart, building materials, pallets and a person. The controls cover an empty-looking aisle, a scene with vehicles outside the prompt's vocabulary, and a covered camera. Reference labels were chosen before inference. The two forecourt stills are from the same clip. The pallet stills come from the same LOCO site. The pilot uses curated images, recorded fixture frames and a generated control, so the counts describe these cases only.

Each model was loaded from a local file and run separately in WSL on an AMD Ryzen 7 7840HS with four PyTorch CPU threads. The runner verifies the image checksums, resizes the longest edge to at most 640 pixels, and passes only image pixels to the detector and to each fixed prompt. SmolVLM uses one view per frame, float32 inference and deterministic decoding. An initial run with default image tiling was stopped after more than two minutes without a scored case. The first prompt asks for one of five exact labels, with invalid responses recorded as rejected outputs. The second asks for a short operator description. The general detector uses a 0.25 confidence threshold. Its taxonomy includes people, and it can also report surrounding vehicles and other supported objects. Vendors' carts, pallets and construction materials have no corresponding classes in that checkpoint.

Use an existing local model environment with Python 3.11 or later, PyTorch 2.11.0, Transformers 5.17.0, Pillow 12.3.0 and Ultralytics 8.4.156. Obtain the pinned model snapshot and place the original image files and matching local frames listed in the manifest in the input directory. The manifest links the four public photos and records the source clips and the generated camera control. The published benchmark contains metadata, and the images and weights are stored separately.

```sh
runner=perception-console/benchmarks/benchmark_obstacle_advice.py
cases=perception-console/benchmarks/obstacle-advice-cases.json
python "$runner" detector --model "$YOLO_WEIGHTS" --manifest "$cases" --images "$CASES_DIR" --out detector.json
python "$runner" vlm --model "$SMOLVLM_SNAPSHOT" --manifest "$cases" --images "$CASES_DIR" --out vlm.json
```

| Local CPU worker | Median inference | 95th percentile | Peak process RSS |
| --- | ---: | ---: | ---: |
| YOLO26s detection | 0.42 s | 0.62 s | 0.95 GiB |
| SmolVLM fixed label | 3.30 s | 3.53 s | 2.18 GiB for both SmolVLM prompts |
| SmolVLM operator caption | 3.50 s | 3.76 s | Same process |

Timings exclude model loading and the warm-up calls. The 95th percentile is the slowest of 11 samples. The weight files used were 20.4 MB for YOLO and 513 MB for SmolVLM. The SmolVLM file matched the published SHA-256 `74dea5904032e5ae99a2e0eef5179e6ac0f1dedc3ab0c7c2a5d4d387c843203e`. Transformers emitted a padding-token configuration warning and completed every case.

The fixed prompt returned `Unknown.` on all 11 cases. The strict parser rejected the trailing punctuation in every result. Treating these outputs as abstentions still gives zero correct identifications across the eight positive cases. The operator caption said “Unsure” six times and produced five unsupported robot descriptions. These included calling the roadside vendor scene “Robot.” and the pallet stack “A robot operator.” The general detector found the real forecourt pedestrian and people in both vendor scenes. It missed the simulated pedestrian and reported a boat in the forecourt control.

After the frozen runs, a diagnostic reused the same frames and asked “Can you describe this image?” With the same 24-token limit, it described rain in Hyderabad and construction materials at the brick site. It omitted both vendor carts, called one pallet stack a wooden crate, and invented a person in the uniform covered-camera image. Several descriptions ended mid-sentence. This same-set check showed that prompt wording changed both the useful details and the mistakes.

Keep the obstacle display and original camera frame as the operator's default. The intended combination is a tracked obstruction from geometry and an optional description of the matched camera crop. Evaluate future descriptions on new events with a clear operator benefit over camera-only review, measure wrong or invented details and abstention, and test event association and latency on the intended compute. Keep geometry, stop and motion decisions under the existing local stack.

### Camera crops from measured depth

The follow-up replay used eight points selected before inference in THUD++ Store Capture 2. The seed selects the nearest measured point from the existing optical cloud within 25 native pixels. The runner projects the 3D point onto the original RGB image with the recording's camera intrinsics. It requires the same capture, optical frame and sample for RGB, point and depth. A 9 × 9 depth patch must contain at least 20 measurements, and its median must agree with the point to within 0.15 m. Accepted points produce a roughly 1.1 × 1.4 m crop at the measured depth, clipped to the image. These are replay settings. The seed selection substitutes for an event producer in this experiment. [THUD++ dataset](https://zenodo.org/records/18459791)

The paired run sends the unmarked full RGB and the crop independently to the same pinned SmolVLM snapshot, with the neutral caption prompt, a 24-token limit and the same four-thread CPU configuration. The full view remains available in the replay when the depth check cannot make a crop. The operator comparison is a single review of the visible targets using the full frame and projected point. Time saved and operator agreement require a separate trial.

```sh
bench=perception-console/benchmarks
python -B -m unittest discover -s "$bench" -p test_obstacle_crops.py
python -B "$bench/obstacle_crops.py" "$THUD_RGBD_ZIP" "$DENSE_RGBD_REPLAY" "$OUTPUT_DIR" \
  --model "$SMOLVLM_SNAPSHOT"
```

Use the RGB-D world exporter to prepare the dense replay. The crop runner writes full images, accepted crops and local geometry and caption reports. Keep captured imagery and weights out of the repository. [RGB-D world exporter](../benchmarks/record_rgbd_world.py)

Six points produced crops. The selected produce display and the last person lacked a cloud point within the seed radius. For the six pairs, a caption counted as a hit when it explicitly named the target type. A product mention alone did not count for stacked boxes, and a store description alone did not count for a person.

| Target in paired frames | Full RGB named target | Measured crop named target |
| --- | ---: | ---: |
| Person | 0/4 | 2/4 |
| Shelving with products | 1/1 | 1/1 |
| Stacked boxes | 0/1 | 0/1 |
| Total | 1/6 | 3/6 |

Median inference was 4.79 s on the full views and 4.96 s on the crops. All six paired targets were identifiable in the original frame with the projected point during the single camera-only review. The model missed one person even in a clear crop and described the full frame as a subway platform. Results come from one indoor sequence and one model. They measure target mentions, regardless of other possible errors in a caption.

Replay fault checks rejected a point from the previous sample, depth from another optical stream, a depth dropout and a point behind the observed surface. An intentionally selected different foreground surface in the same frame passed. Depth corroboration supports the projection, and the event producer must still associate the point with the intended obstruction.

Use the marked full camera view as the baseline for operator review. The crop can focus a future model on the right area. Before using its captions, test a model on distinct events and measure whether the operator learns something sooner than from the marked frame alone. Include correctly and incorrectly associated points, missing depth, outdoor vendor equipment and construction materials with registered sensor data.

## Gazebo verification

Use a built [guarded simulation checkout](https://github.com/deepkukreja/robot-buildworks-simulation/tree/4406eaa1d865d2c42740c13c8a1b68d7d2bf310d) and its warehouse map. The trials used ROS 2 Jazzy and Gazebo Harmonic with camera processing disabled. Use unused loopback domains and run the trials sequentially.

```sh
source /opt/ros/jazzy/setup.bash
source "$SIM/install/setup.bash"
map="$SIM/maps/guarded_small_warehouse/nav2_map.yaml"
python3 "$SIM/src/control/rlai_motion_supervisor/scripts/verify_route_scenario.py" \
  --scenario nominal --domain 101 --map "$map" --out /tmp/rbw-detour \
  --loopback-udp --dynamic-obstacle --scan-occlusion --remove-dynamic-obstacle --reenter-cleared-space
python3 perception-console/ros/check_unclassified_obstacles.py \
  --domain 100 --map "$map" --out /tmp/rbw-obstacle-check
```

The first run inserts an unlabelled box while the robot is moving. It compares the original and updated paths, scores the executed path against padded clearance and tests a new explicit goal after LiDAR confirms removal. The second runs the installed Collision Monitor and Nav2 planner against Gazebo LiDAR. It checks a crossing, an exact goal covered by a materials box, and the guarded stop. The monitor's filtered velocity goes to a test subscriber. In the moving case, a test adapter latches the simulation's existing local software stop when the monitor reports the crossing.

In the observed detour run, the first measured clear replacement path arrived at 0.653 simulation seconds after box appearance. The observed global costmap marked the box after 1.117 simulation seconds. The executed path kept at least 0.123 m of sampled conservative clearance around the padded footprint. After the obstacle cleared, the robot stayed idle until a new explicit goal was admitted and reached the former obstacle area.

The crossing monitor reduced a 0.20 m/s test command to zero. With the guarded motion test adapter enabled, the moving simulated robot reached confirmed standstill 0.68 simulation seconds after the observed stop state, with 0.381 m minimum sampled conservative clearance around the padded footprint. The stop stayed latched after the cylinder left. For the materials box, the planner returned `GOAL_OCCUPIED` with an empty path. Once a fresh scan cleared the goal, the same request returned a 24-pose path.

The successful WSL runs used Gazebo Sim 8.14 with explicit EGL headless rendering for the private simulator and the installed mesh package parent on `GZ_SIM_RESOURCE_PATH`. An earlier headless attempt timed out at the clock readiness gate before any goal was sent.

These are simulation measurements. The blocked-goal test concerns an exact occupied destination. Hardware stopping distances, coverage around low or high objects, and operation of the advisory model require independent validation.
