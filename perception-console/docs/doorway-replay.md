# Synchronized doorway replay

The **Doorway crossing** workspace opens from Robot view or from the source menu in [Perception replay](surround-replay.md). **Map** shows the fixture map, rig pose, scripted route and a marker for the Gazebo person reference. **Surround** shows the same scene from behind the robot with a person model and optional LiDAR returns. **Cameras** shows the recorded front camera and its calibrated route overlay. All three select the same recorded sample from one timeline.

The vehicle is a D3 design profile positioned by the simulated sensor rig. The map comes from the authored Gazebo scene. LiDAR returns and camera pixels come from Gazebo sensors. The displayed person position comes from the time-aligned simulator reference.

The capture uses ROS simulation time. A LiDAR stamp anchors each scene frame, and the existing observer transforms its returns into map coordinates. The recorder resolves the rig pose at the same stamp and pairs the most recent camera image within 100 ms. CameraInfo and stamped TF support the projected route overlay. The replay preserves the map revision, the original acquisition stamps, and unknown cells. It looks up recorded frame times when seeking. During the injected camera gap, the camera panel clears while geometry continues advancing. [Gazebo Harmonic sensors](https://gazebosim.org/docs/harmonic/sensors/) · [ROS–Gazebo bridge](https://github.com/gazebosim/ros_gz/blob/jazzy/ros_gz_bridge/README.md)

## Capture and playback

Run the following in an environment with Gazebo Harmonic, ROS 2 Jazzy, the Gazebo transport Python bindings, ROS bridge and MCAP storage, NumPy and OpenCV. Use a fresh capture directory and an unused local ROS domain. The runner starts its own headless simulator and recording processes. Pose requests go only to the isolated Gazebo fixture.

```sh
cd perception-console
ROS_DOMAIN_ID=131 bash ros/run_doorway.sh /absolute/path/to/doorway-capture
python3 ros/verify_doorway.py /absolute/path/to/doorway-capture
npm run build
RBW_PORT=4191 RBW_DOORWAY_CAPTURE=/absolute/path/to/doorway-capture/replay.json npm start
```

Open `http://127.0.0.1:4191/?source=doorway-replay` or select the recording from **Source**. Use playback or scrub to the crossing. The two timeline markers mark camera loss and recovery. The input is discovered only when the configured capture validates.

The browser benchmark checks view switching during pause and playback, the shared frame stamps, doorway links, and the missing-camera and missing-recording states.

```sh
node benchmarks/check-doorway-workspace.mjs /absolute/path/to/doorway-capture/replay.json
```

The capture directory contains the raw ROS bag, the compact browser replay, and the separate model-pose reference used by the verifier. The raw recording retains RGB and CameraInfo, LiDAR, TF, the fixture map and route, and the Gazebo clock. The verification script checks acquisition skew, the visible crossing model's color region against its expected projection, returns close to the model in map coordinates, and camera loss. The comparison to the nearest Gazebo model sample checks pose timing, with both estimates sourced from Gazebo. The fixture demonstrates replay alignment. SLAM, a Nav2-produced route for this scene, and model-based semantic detections require separate verification.

## Obstruction evidence

Generate the optional obstruction evidence for a doorway capture from the `perception-console` directory. The exporter uses the saved LiDAR, route, and camera calibration to test a geometric obstruction. It writes `obstruction-evidence.json` alongside `replay.json` and reads the camera intrinsics from the sibling `fixture-truth.json`.

```sh
python3 -B benchmarks/export_doorway_evidence.py /absolute/path/to/doorway-capture/replay.json
```

Map, Surround and Cameras show the same evidence status at the playhead. Cameras draws an outline after three consistent observations, on the matching recorded acquisition. Ambiguous evidence and missing frames clear the outline. When the camera is unavailable, the status can still report the result of a valid LiDAR observation. The bridge checks the evidence against the capture digest and recorded sensor timestamps. If the evidence file is absent or mismatched, the capture remains playable and reports evidence as unavailable. The displayed person model still represents the time-aligned Gazebo reference. See [Obstacle association research](obstacle-association-research.md) for the confirmation rule and results.

## Verification

The final Gazebo run recorded 120 display frames over 23.8 seconds. All 114 paired camera and LiDAR frames had the same simulator timestamp. The other six frames are the injected 1.2-second camera gap. Twenty frames in the crossing window contained multiple LiDAR returns within the model's reference bounds. The visible jacket's projected centre differed from its measured image region by a median of 3.2 pixels across nine eligible frames. These measurements apply to the simulated rig and scene.

Desktop and mobile Edge checks exercised the real recording through the browser. Backward seeking restored the same image, both views advanced on the shared playhead, and the picture cleared independently during the gap. The production build and all 38 console tests passed.
