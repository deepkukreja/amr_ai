# RGB-D and LiDAR registration during motion

The guarded Gazebo robot completed one short Nav2 goal in the small warehouse. The perception observer used a concurrent SLAM Toolbox map built from the same robot's 2D scans and odometry. The drive stack kept its existing AMCL and motion-supervisor admission. [Guarded simulator contract](https://github.com/deepkukreja/rbot/blob/d6af692e0754ed7f4b39dbd6a1fb4d58844b143b/docs/guarded_simulation.md)

## Results

| Check | Observed result |
| --- | --- |
| Guarded goal in the control map | (1.40 m, 0.20 m), heading 0.35 rad. Nav2 succeeded |
| Ground-truth motion across accepted sensor pairs | 1.19 m from the stationary anchor, 0.239 rad heading span |
| Peak ground-truth speed and turn rate | 0.313 m/s and 0.268 rad/s |
| Paired observations while moving | 41 across 4.025 s of simulation time, including nine turning samples |
| Camera-axis agreement on 8,423 overlapping returns | 1.28 cm median and 3.21 cm P90 |
| Largest accepted LiDAR to RGB-D acquisition skew | 97 ms |
| Depth on the known warehouse wall | 8,616 points, −0.70 cm median signed offset, 1.90 cm P90 absolute offset |
| LiDAR on the same wall | 7,045 points, −0.60 cm median signed offset, 4.00 cm P90 absolute offset |

The audit pairs each depth acquisition to exact or bracketed Gazebo ground truth, with at most 100 ms between the bracketing records. Motion samples require at least 0.05 m/s translation or 0.10 rad/s rotation. The fixed landmark is the west face of `corridor_a_wall_west` at Gazebo world x = 6.90 m. One stationary base pose aligns the SLAM map with Gazebo world for the comparison. The wall check uses points within 0.25 m of that plane, y from −3 to 4.5 m and z from 0.20 to 2.20 m. The reported offsets describe that selected wall patch. The shared camera-axis comparison checks the paired native depth image over the camera field of view. The two measurements cover a single simulated route.

After the goal finished, briefly pausing the isolated odometry relay cleared both map-registered clouds while the camera and optical depth preview kept advancing. Resuming the relay restored both clouds. The perception map and transforms were carried on their own topics. The graph check confirmed that AMCL published to `/tf` and SLAM Toolbox published only to `/rbw/perception_tf`.

The local MCAP contains 1,439 exact RGB, depth and depth-frame CameraInfo triplets, three distinct occupancy grids and 2,375 Gazebo ground-truth odometry samples. Across the full recording, the ground-truth displacement was 1.20 m and the heading change was 0.242 rad. The final recorded linear speed and turn rate were zero. Eight Python depth tests and 42 console tests passed.

## Operator replay

**Robot view → Source → Moving SLAM replay** displays the SLAM Toolbox occupancy grid, LiDAR returns, RGB-D depth in map coordinates and front camera together. The launcher exposes the source only when the configured recording validates. The timeline uses the original intervals between acquisitions, measured from the first displayed frame. Use **View → Occupancy** for an overhead map or **Front depth** for the raw optical depth preview.

The offline exporter reads the MCAP without starting a ROS graph. Each camera image, optical depth and depth calibration share an exact acquisition timestamp. The exporter uses the most recent grid at or before the camera and evaluates TF at each measurement's timestamp. LiDAR is independently registered using a return no more than 100 ms before the camera. Interpolation through an odometry gap longer than 150 ms is rejected. A missing LiDAR match clears registered depth while leaving the camera, raw depth and last observed map available.

The 7.92-second clip exported from the verified run has 41 camera and optical depth samples, three map revisions and 40 RGB-D/LiDAR pairs. The browser shows one missing alignment at 6.930 s and recovery at 7.128 s. These replay counts describe the exported clip. The audit results above used a separate sampling rule.

```sh
source /opt/ros/jazzy/setup.bash
python3 -B ros/export_slam_replay.py "$bag" "$out/moving-replay.json" \
  --start-ms 78400 --end-ms 86400 --step-ms 170
npm run build
RBW_SLAM_CAPTURE="$out/moving-replay.json" npm start
```

Open `http://127.0.0.1:4180/?source=moving-slam`. Use the ROS clock bounds from your own capture when exporting another bag.

## Reproduce

Use ROS 2 Jazzy with the installed guarded warehouse fixture at `d6af692`, depth and 3D LiDAR enabled, its validated map and a private localhost ROS domain. Start the existing supervisor and supervised navigation launch. In separate terminals with the same ROS environment, relay base odometry and start a second transform tree for mapping.

```sh
python3 -B ros/shadow_mapping_tf.py

ros2 run slam_toolbox async_slam_toolbox_node --ros-args \
  --params-file "$rbot/install/rlai_mapping/share/rlai_mapping/config/slam_toolbox_online_async.yaml" \
  -p map_frame:=perception_map -p map_update_interval:=1.0 \
  -r /tf:=/rbw/perception_tf -r /map:=/rbw/perception_map -r /map_metadata:=/rbw/perception_map_metadata

ros2 lifecycle set /slam_toolbox configure
ros2 lifecycle set /slam_toolbox activate
```

Start the observer and audit from the console directory in separate terminals. Use a fresh local output directory and an unused completion marker path.

```sh
python3 -B ros/stream_ros.py "$out/world.json" --site 'Small warehouse · Moving SLAM audit' \
  --mode simulation --map-topic /rbw/perception_map --camera-topic /depth_camera/image_raw \
  --camera-info /depth_camera/camera_info --depth-topic /depth_camera/depth --register-depth \
  --ros-args -p use_sim_time:=true -r /tf:=/rbw/perception_tf

python3 -B ros/verify_depth_registration.py "$out/world.json" "$out/agreement.json" \
  --samples 15 --timeout 100 --moving-wall 6.9 -3 4.5 0.20 2.20 --complete-on "$out/goal.exit" \
  --ros-args -p use_sim_time:=true -r /tf:=/rbw/perception_tf
```

After the audit writes `agreement.anchor.json`, use the existing guarded helper for one simulated goal. Save its outcome and create the completion marker when the helper exits. Use the normal guarded preflight and cleanup. [Guarded goal helper](https://github.com/deepkukreja/rbot/blob/d6af692e0754ed7f4b39dbd6a1fb4d58844b143b/src/control/rlai_motion_supervisor/scripts/send_guarded_goal.py)

```sh
status=0
python3 -B "$rbot/src/control/rlai_motion_supervisor/scripts/send_guarded_goal.py" \
  --x 1.4 --y 0.2 --yaw 0.35 --cancel-after 48 || status=$?
printf '%s\n' "$status" > "$out/goal.exit"
```
