# Crossing target in the SLAM map

Open **Robot view → Source → Crossing target replay**. The purple outline marks the simulated jacket in the recorded front camera. The purple point is one measured depth sample on the jacket surface, transformed to the SLAM map. The readout gives optical-axis depth in metres.

The fixture uses the largest orange connected component as its input mask. The RGB camera, depth image and both camera calibrations must share an acquisition time. Matching image dimensions, intrinsics and optical frames verify pixel alignment. The exporter erodes the mask, chooses an observed point near its median valid depth and transforms the point at the same source timestamp. Missing depth or transform removes the map point while a valid camera outline remains visible. An independently missing LiDAR return clears the registered clouds. The jacket point can remain when its own RGB-D and transform evidence is valid.

## Verified simulation

The replay has 52 frames over 8.414 s. The jacket moved 4.35 m laterally. Gazebo odometry measured 0.423 m of robot displacement and a final stationary pose in the captured interval. Nine scored frames had robot speed at or above 0.05 m/s.

The guarded goal was accepted. The saved ROS action result was `ABORTED` (status `6`, error `60002`) with the combined reason `LOCAL_INHIBIT_OR_STATUS_LOSS`. The saved result leaves the outcome timestamp and the specific trigger unknown. [ROS 2 Jazzy action status definitions](https://github.com/ros2/rcl_interfaces/blob/jazzy/action_msgs/msg/GoalStatus.msg)

All 52 jacket points were scored against the recorded Gazebo model poses, using a single stationary robot pose to align SLAM and Gazebo world coordinates. The distance to the jacket box surface was 0.80 cm median and 1.10 cm at the 95th percentile. The experiment measures simulated geometric placement with a color mask.

## Reproduce

Start the guarded warehouse and isolated SLAM observer described in [Moving depth registration](moving-depth-registration.md). Use a private ROS domain and Gazebo partition. From the console directory, spawn the visual fixture and bridge its pose service.

```sh
ros2 run ros_gz_sim create -world small_warehouse -file "$PWD/ros/crossing_target.sdf" -x 4.1 -y 3.25
ros2 run ros_gz_bridge parameter_bridge \
  '/world/small_warehouse/set_pose@ros_gz_interfaces/srv/SetEntityPose'
```

Record the following topics to a fresh MCAP directory. Start the target mover after the recorder discovers the sensors. For simultaneous motion, use the same guarded goal helper after the mover writes its start stamp. Finalize the bag after the target motion and supervised goal end.

```sh
ros2 bag record -s mcap --use-sim-time -o "$bag" --topics \
  /clock /tf_static /rbw/perception_tf /rbw/perception_map /depth_camera/image_raw \
  /depth_camera/depth /depth_camera/camera_info /lidar_3d/points /gazebo/ground_truth/odom

python3 -B ros/move_crossing_target.py "$out/target-truth.json" --ready "$out/start-ms.txt"

start="$(cat "$out/start-ms.txt")"
python3 -B ros/export_slam_replay.py "$bag" "$out/crossing-replay.json" \
  --start-ms "$start" --end-ms "$((start + 8470))" --step-ms 155 --crossing-mask
python3 -B ros/verify_crossing_anchor.py "$bag" "$out/crossing-replay.json" "$out/target-truth.json"
npm run build
RBW_CROSSING_CAPTURE="$out/crossing-replay.json" npm start
```
