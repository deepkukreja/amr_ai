# State-aware replay

Open **Tools → State-aware replay** in the perception console. Select a recording, play it or scrub to an observation, and type a status question. The operator panel and replies use the same current context. The replay bridge serves the context through `GET /api/v1/behavior-replay`. The page answers questions locally and records assistance in the replay operator panel.

The bridge accepts a blocked Storage recording through `RBW_WAREHOUSE_BLOCKED`. The replay identifies the occupied destination cell from the recorded global costmap observation and displays the guarded action's terminal result separately. After a verified zero-motion hold following clearance, the previous goal remains interrupted. A later explicit retry is a separate goal. The browser benchmark accepts the blocked record as an optional third argument after the nominal and frozen-scan records.

In the fresh-map Gazebo qualification, both fault runs loaded the same [saved SLAM map](https://github.com/deepkukreja/robot-buildworks-simulation/tree/65ce4d1d4250e324559f68df17c5669c86282265/docs/evidence/saved_map_handoff) as the nominal run. The stale-scan case returned action error `60008` with a separate supervisor `SCAN_STALE` observation and reached wheel standstill in 1.115 s against the 1.50 s limit. The occupied Storage case returned `INITIAL_NAV2_VELOCITY_TIMEOUT` (`60003`). The wheels held after clearance, and a fresh goal reached Storage within 0.198 m. The operator panel and typed assistant agreed on the two recorded outcomes and reported one assistance incident per case.

Set `RBW_UNFAMILIAR_REPLAY` to the version 1 synchronized Gazebo world recording described in [Live obstruction in Fleet](live-obstruction-fleet.md). Tools → State-aware replay lists **Unfamiliar object · Doorway** beside the warehouse recordings. The **First confirmed obstruction** jump shows the recorded incident and its marked camera image. **End of observation** shows when the recording no longer confirms the object. The same incident supplies the typed answer to “What happened just now?” The recording leaves the stop reason unknown. The bridge serves marked camera frames only for validated observations and loads their JPEGs separately from the replay metadata.

At the recorded outcome or recovery for Frozen scan and Blocked Storage, and at the observation or its end for Unfamiliar object, use **Play English audio** under **Ask the robot**. The button displays the reply it plays. Switching recordings or moving the timeline stops playback. Fleet accepts questions in English, Hindi, and Hinglish and always replies in English. Robot-local assistants can use the multilingual resolver.

### Prepare local reply audio

With the three recordings configured, run `node benchmarks/plan-replay-audio.mjs http://127.0.0.1:4197 > replay-audio-plan.json` from `perception-console/`. The plan lists English replies and filenames derived from their language and exact text. The Windows bench renders the plan with `benchmarks/render-replay-audio.ps1 -Plan replay-audio-plan.json -OutputDirectory ./local-replay-audio` using the local English SAPI voice. Set `RBW_REPLAY_AUDIO_DIR` to the generated folder before restarting the bridge. The browser plays the local WAVs by GET. The operator bridge exposes only English clips that match an outcome from a configured recording, even when older localized files are present in the audio directory.

Use the recorded supervisor reason, sensor evidence, and clearance state as the source of operator alerts. The text template determines the words, and synthesis reads the selected template. ROS diagnostics and Open-RMF issue tickets also carry structured state and supporting details for operator software. [ROS diagnostic message](https://github.com/ros2/common_interfaces/blob/rolling/diagnostic_msgs/msg/DiagnosticStatus.msg) · [Open-RMF issue tickets](https://github.com/open-rmf/rmf_ros2/blob/main/rmf_fleet_adapter/include/rmf_fleet_adapter/agv/RobotUpdateHandle.hpp)

## Run with the existing captures

Set `captures` to the shared AMR workspace's local `outputs` directory. From `perception-console/` run the following commands. They use the saved Gazebo artifacts and need no running ROS graph.

```sh
npm ci
npm run build
captures=/absolute/path/to/amr/outputs
export RBW_DOORWAY_CAPTURE="$captures/doorway_replay_20261129/pass-4/replay.json"
export RBW_CROSSING_CAPTURE="$captures/crossing_slam/pass1/crossing-replay.json"
export RBW_GUARDED_CROSSING_OUTCOME="$captures/crossing_slam/pass1/goal.log"
RBW_PORT=4201 npm start
```

Open [the replay](http://127.0.0.1:4201/behavior-replay). The source recordings need to be present locally. The Doorway loader also reads and verifies the optional sibling `obstruction-evidence.json`.

| Intent | English | हिन्दी | Hinglish |
| --- | --- | --- | --- |
| Destination | Where are you going? | आप कहाँ जा रहे हैं? | Tum kahan ja rahe ho? |
| Explanation | Why did you stop? | आप क्यों रुके? | Aap kyun ruke? |
| Recent events | What happened just now? | अभी क्या हुआ? | Abhi kya hua? |

The typed interface recognizes a fixed set of phrasings for those three intents. If the operator asks why the robot is waiting, the reply uses the same explanation as the stop question. The **Recorded outcome** step shows the guarded interruption, and playback reaches this step on its own.

## What the recordings establish

| Recording | World snapshot | Mission or event evidence |
| --- | --- | --- |
| [Doorway crossing](doorway-replay.md), pass 4 | V1, `ROS_SENSOR_FIXTURE`, `ROS_SIM`, `map`, capture SHA-256 `696e2960c8dcace879c9c67cedca4bd42a340de9f4b03eb576136c4b761819bb` | Scripted fixture route with a replay destination label. The obstruction sidecar is bound to the capture, camera and LiDAR acquisition. An unclassified obstruction is first confirmed at 18,800 ms ROS sim. Camera loss and recovery occur at 24,200 ms and 25,400 ms. |
| [Guarded crossing](crossing-anchor-replay.md), pass 1 | V1, `ROS_MONITOR`, `ROS_SIM`, `perception_map`, capture SHA-256 `9adae3bd65517f8baca03155f6cf6028f16dafeba653307aa6838119ef35ebe0` | The local `capture.sh` requested a crossing waypoint at (1.4 m, 0.2 m, 0.35 rad) in the control `map` frame. The companion `goal.log` returned accepted, ROS status 6 (`ABORTED`), error 60002 and `LOCAL_INHIBIT_OR_STATUS_LOSS`. Its SHA-256 is `d3e95cc1939b380eed9fbe45dbe9f48fcdd5375fcb55b5c2f373511b316da4f5`. |

The guarded navigation adapter returns 60002 if its local health check fails while a goal is active. This code covers a local inhibit or loss of the status signal. The goal helper logs the result fields without the goal ID or acquisition time. The replay checks both file digests, presents the result after the 52 timed samples, and leaves its time and sensor health at interruption unknown. The two recordings use independent simulation sessions. [Guarded adapter source](https://github.com/deepkukreja/robot-buildworks-simulation/blob/4406eaa1d865d2c42740c13c8a1b68d7d2bf310d/src/control/rlai_motion_supervisor/rlai_motion_supervisor/nav_adapter.py) · [Guarded goal helper](https://github.com/deepkukreja/robot-buildworks-simulation/blob/4406eaa1d865d2c42740c13c8a1b68d7d2bf310d/src/control/rlai_motion_supervisor/scripts/send_guarded_goal.py)

The context retains site, declared mission and destination, front camera, LiDAR and localization evidence, obstruction, supervisor outcome, assistance and the last five events. It accepts recorded observations against the source clock. The replay allows a 250 ms snapshot age and a 100 ms sensor acquisition age. Missing, stale and untimed observations are unknown. A fresh unrelated observation can stay available during a camera outage. Unconfirmed obstruction evidence leaves occupancy unresolved. The mission and event history are scoped by recording, capture digest, session and mission. Seeking reconstructs the history up to the selected sample. Resetting starts at the first sample. The recorded abort creates one assistance event for that incident during playback, independently of questions.

For a substituted capture the replay shows its validated observations with unknown mission and destination. Without the exact guarded result the verified guarded capture still plays with unknown supervisor outcome and no assistance event.

## Receiving-to-Storage run replay

The behavior page also accepts the [Slam named-route fixture record](https://github.com/deepkukreja/robot-buildworks-simulation/blob/f3a24c8/docs/receiving_to_storage.md). Start an isolated preview with one or both paths set. Each path points to the corresponding run's `integration.json` or the same published JSON evidence.

```sh
export RBW_WAREHOUSE_NOMINAL="/absolute/path/to/nominal/integration.json"
export RBW_WAREHOUSE_FROZEN="/absolute/path/to/frozen/integration.json"
npm ci
npm run build
RBW_PORT=4202 npm start
```

Open [State-aware replay](http://127.0.0.1:4202/behavior-replay). Use **Goal admission**, **Recorded outcome**, **Stale scan** and **Input restored** to inspect the supported events. The page shows one operator assistance event when an accepted run aborts after a recorded stale-scan inhibit, or returns the known local-inhibit or status-loss abort. The recovery step preserves the interrupted mission and the historical assistance event. A fixture that ends before a guarded result keeps that result unknown and retains its recorded verification outcome.

The adapter accepts `schema_version: 1` records from producer `f3a24c8` and its [nominal abort correction `baf7faf7`](https://github.com/deepkukreja/robot-buildworks-simulation/blob/baf7faf7edca250c5de7dfb082223282c99e00ba/docs/receiving_to_storage.md). It checks the following fields from a single run.

| Evidence | Fields used |
| --- | --- |
| Identity | `run_id`, `mission_id` formed from `route.id:run_id`, `case`, `fixture_sha256`, site and map hashes, guarded profile and revision hash |
| Route | `route.from` Receiving at (0, 0, 0), `route.to` Storage at (2, 0, 0), control `map` frame |
| Goal | `goal.action` and `goal.id`, request, admission and terminal fields |
| Fault and recovery | `sensor.injected_fault` and its fixture time, `supervisor.first_inhibit`, and the explicit `verification.checks.restored_input_did_not_reacquire_or_resume` result |
| Stop evidence | `verification.passed`, `stop.zero_after_fault_wall_s`, `stop.standstill_after_fault_wall_s` and `stop.standstill_gate_passed` |
| Arrival and settlement | Successful scored `goal.arrival_truth`, and separate optional terminal-settle samples in `goal.truth_at_terminal_settle`, `supervisor.at_terminal_settle` and `stop.at_terminal_settle` |

The timeline orders the submitted goal, admission, fault, inhibit and result by fixture monotonic time within one run. It distinguishes message source stamps from the fixture's observed ROS simulation time. V1 provides explicit recovery evidence without a recovery timestamp. The page shows recovery after the timed events, with time unknown. The range-control capture supplies no time-aligned camera or localization state for these events. The supervisor's stale-scan report is retained as unknown LiDAR health with stale evidence. The guarded action's `SCAN_OCCLUSION_STALE` terminal reason and the supervisor's `SCAN_STALE` health reason are displayed independently. The panel keeps unscored zero or standstill measurements unknown alongside the producer's gate result.

```sh
node benchmarks/check-warehouse-behavior.mjs "$RBW_WAREHOUSE_NOMINAL" "$RBW_WAREHOUSE_FROZEN"
```

The benchmark checks the matching run profiles, separate goal identities, a successful nominal goal, a frozen-scan abort, automatic assistance, recovery, the shared reply and operator reason, and replay reset. It uses a private loopback bridge and the same Playwright settings as the legacy replay check below.

For a nominal abort, **Stale scan** shows an in-goal supervisor observation even when the fixture injected no fault. The shared explanation retains the action's result and the panel displays the independent supervisor health reason. **Terminal settle** displays time since result receipt for each observed sample, with each source or observed simulation timestamp labeled. Abort arrival remains unknown. The following benchmark uses the corrected published nominal abort and a frozen-profile trace that failed at startup.

```sh
node benchmarks/check-warehouse-abort.mjs /absolute/path/to/nominal_abort.json /absolute/path/to/startup/integration.json
```

## Verification

```sh
npm test
npm run build
node benchmarks/check-behavior-replay.mjs \
  "$RBW_DOORWAY_CAPTURE" "$RBW_CROSSING_CAPTURE" "$RBW_GUARDED_CROSSING_OUTCOME"
```

The browser benchmark requires Playwright and defaults to Microsoft Edge. Set `RBW_PLAYWRIGHT_MODULE` to the installed package if it is outside the checkout and `RBW_CHROMIUM_CHANNEL` to use another installed Chromium channel. It runs a fresh loopback bridge, tests the real recording pair at desktop and phone widths, and prints a JSON receipt with the replies and event evidence.

## Offline speech on Jetson Orin NX 16 GB

The [offline host evaluation](offline-speech-replay.md) records the typed reference and compares approved local WAV transcriptions against it using the same replay samples.

1. Add push-to-talk input to this replay behind the existing typed intent interface. Start with consented, locally stored 16 kHz mono WAV fixtures for all three intents in English, Hindi and Hinglish. Include Devanagari and Roman-script transcripts for the same Hindi phrases, code-switching, machinery noise, silence and unrelated speech. Use the same snapshot when comparing typed and transcribed answers.
2. Build a pinned `whisper.cpp` revision for Jetson and benchmark multilingual `base` at `q5_0` first. Compare `small` only if recognition needs improvement. Sweep explicit `en` and `hi` language hints and automatic detection on the code-switched fixtures. Keep transcription in the original language. Score intent accuracy, false intents on noise or silence, end-of-utterance latency and peak memory. Compare CPU and CUDA alongside the normal perception, camera, LiDAR, SLAM and Nav2 load. Capture Jetson power, clocks, thermals and memory on the actual carrier. [Whisper CLI](https://github.com/ggml-org/whisper.cpp/tree/master/examples/cli) · [Multilingual and quantized models](https://github.com/ggml-org/whisper.cpp/tree/master/models) · [NVIDIA Jetson documentation](https://developer.nvidia.com/embedded/develop/documentation)
3. Use the current deterministic reply templates and the same reason and event IDs to select local playback. Start with pre-rendered Hindi and English clips and recorded Hinglish variants for the finite replay answer set. Review spoken place names and code-switches with bilingual listeners. Evaluate local bilingual synthesis when destinations and answers extend beyond that set. Log fixture ID, transcript, intent, selected response and latency during tests. Keep the text reply visible.
4. In a later isolated Gazebo increment, resolve a spoken destination to an unambiguous configured site and `map` waypoint. Confirm the resolved destination with the operator for the first simulation trial. Submit the confirmed request through the existing guarded `navigate_to_pose` action and preflight with a freshly stamped goal. Exercise one approved goal and rejection for an ambiguous alias, stale status or an unavailable supervisor. The adapter validates the request, uses the normal control lease, owns cancellation and sends the terminal outcome back to the behavior context. Motion and recovery stay supervisor-owned.

The replay milestone verifies typed behavior on saved Gazebo evidence. The speech runtime, board resource budget, live operator delivery and the later spoken destination simulation still need verification.
