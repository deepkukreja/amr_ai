# Robot Buildworks perception console

A read-only browser view for AMR perception and operations. Warehouse and outdoor loading-yard scenarios use the same D3 robot profile, world stream and operator layout. The viewport also accepts an older Gazebo route replay as recorded, including its map, truth pose, wheel speed and localization covariance.

## Run locally

With Node.js 22.12 or newer and a WebGL 2 browser, run these commands from this directory.

```sh
npm ci
npm test
npm run build
npm start
```

Open [the console](http://127.0.0.1:4180/). Choose an indoor scenario, the outdoor loading yard or an available recording using **Source**. **View** selects Follow, Bird’s-eye, Point cloud, Semantic, Occupancy or Debug. The inspector switches between robot state, object tracks and sensor diagnostics. **Freeze view** pauses the browser view. Playback adds seek, speed and event markers.

The server listens on IPv4 loopback. Set `RBW_PORT` to use another port. There are no command endpoints.

## Existing Gazebo evidence

The route replay entry appears only when the local route evidence is present. The bridge reads the existing Windows delivery in `../outputs/route_validation` when available. To use it from a different checkout, set `RBW_ROUTE_EVIDENCE` to the local `route_validation` directory before starting. It expects `evidence/nominal_91` and `reference_configuration/map` under that directory. The recorded source remains Gazebo simulation. Its reference map is downsampled conservatively for viewing.

The [synchronized doorway replay](docs/doorway-replay.md) displays recorded Gazebo camera frames beside the time-aligned LiDAR, fixture map and rig pose. Point `RBW_DOORWAY_CAPTURE` at the validated `replay.json` before starting the bridge.

The [state-aware replay](docs/behavior-replay.md) uses the Doorway recording and a separate guarded crossing trial to show mission context, typed replies in English, Hindi and Hinglish, and operator assistance.

Robot view and Perception replay use the same 3D person and forklift models. The camera simulation uses the same person model for its scripted crossing. In the warehouse scenarios, racks come from the authored site layout and the simulated sensors report tracks for actors they can observe. The doorway replay uses the time-aligned Gazebo person reference. In ROS, the class models are illustrations at reported map positions. The depth replay displays the recorded image boxes and depth samples.

The [RGB-D detection replay](docs/rgbd-detection-replay.md) shows person detections and sampled camera-relative depth from a real indoor recording. Set `RBW_RGBD_CAPTURE` and open `/rgbd` to use that pilot.

## Engineering notes

- [System architecture and project inventory](docs/system-architecture.md)
- [Integration contracts and ROS topics](docs/integration-contracts.md)
- [Unclassified obstacles and optional camera explanations](docs/unclassified-obstacles.md)
- [Indoor/outdoor operator-view research](docs/operator-view-research.md)
- [Development status and acceptance gaps](docs/development-status.md)
- [Recorded Nav2 plan view and ROS capture](docs/nav2-plan-view.md)
- [Continuous ROS stream, Gaussian splatting research and integration plan](docs/ros-stream-plan.md)
- [Camera perception roadmap and verified front depth view](docs/camera-perception-roadmap.md)
- [Four-camera replay trial and teleoperator evaluation](docs/teleoperator-camera-layout.md#replay-trial)
- [Live camera bring-up and WebRTC gateway check](docs/live-camera-bringup.md)

Simulation provides generated sensor observations and scripted scenario events. The console also supports replay and an opt-in read-only ROS stream for maps, navigation paths, LiDAR, RGB and metric depth previews. Physical sensor and controller validation are tracked in the integration plan.
