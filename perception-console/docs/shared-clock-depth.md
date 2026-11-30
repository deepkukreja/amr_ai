# Shared-clock depth and LiDAR

The ROS sensor stream can place RGB-D depth alongside LiDAR in the SLAM map. In Follow, Point cloud and Debug views, amber points show camera depth and cyan points show LiDAR. Both use the native sensor messages with acquisition-time transforms. The occupancy grid continues to come from SLAM Toolbox in the warehouse run. [ROS CameraInfo message](https://github.com/ros2/common_interfaces/blob/jazzy/sensor_msgs/msg/CameraInfo.msg) · [ROS depth encoding](https://github.com/ros-infrastructure/rep/blob/master/rep-0118.rst)

## Registration contract

- RGB, depth and the depth optical frame's CameraInfo must have an exact ROS timestamp match. When a pair is available, the console’s RGB tile and depth preview use that same acquisition.
- Each LiDAR point is transformed at the LiDAR message timestamp. Depth pixels are unprojected using the matching depth intrinsics and transformed at the depth message timestamp. The two clouds share a map frame and may differ by up to 100 ms at the browser contract's millisecond precision.
- The depth projector accepts pinhole calibration with zero distortion, native dimensions, and no cropped ROI or binning. It supports `32FC1` in metres and `16UC1` in millimetres. It skips invalid and zero depth and bounds the payload to 1,024 measured points.
- Missing depth, mismatched calibration, unavailable stamped TF, or an out-of-window LiDAR sample clears the projected depth layer. The browser can still show valid independent camera and LiDAR layers.

## Reproduce

Use the installed rbot small warehouse simulation with SLAM Toolbox, RGB-D and 3D LiDAR enabled, and a private ROS domain. In the observer environment, source the same ROS underlay and overlay. Select the existing **ROS sensor stream** in the console after starting its bridge with `RBW_ROS_WORLD_FILE` pointed at the observer output. [Warehouse launch setup](ros-stream-plan.md#stationary-gazebo-integration)

```sh
python3 -B ros/stream_ros.py "$out/world.json" \
  --site 'Small warehouse · Gazebo' --mode simulation \
  --camera-topic /depth_camera/image_raw --camera-info /depth_camera/camera_info \
  --depth-topic /depth_camera/depth --register-depth --ros-args -p use_sim_time:=true
```

Run the comparison in a second terminal with the same ROS environment.

```sh
python3 -B ros/verify_depth_registration.py "$out/world.json" "$out/agreement.json" \
  --ros-args -p use_sim_time:=true
```

The comparison projects the registered LiDAR returns into the paired raw depth image and reports the difference along the camera optical axis wherever the native depth is valid. This uses two simulated sensors viewing the same geometry. Occlusion and limited common field of view affect which rays can be compared.

## Verified warehouse run

ROS 2 Jazzy and Gazebo Harmonic 8.14 used one simulation clock on the installed rbot checkout at `47af3fc3780bd582837f48ce3785d3d68834a1b7`. The depth optical origin was 0.237 m forward and 0.1875 m above the base origin. The measured RGB-to-depth optical transform was identity. All 12 audited pairs were within 46 ms and supplied 2,460 common returns. The optical-axis range difference had a median of 1.24 cm and a 90th percentile of 2.95 cm.

A 4.668 s MCAP sample from the same run retained all 140 depth frames with an exact RGB and depth CameraInfo match, 46 LiDAR messages, four SLAM maps, static and dynamic TF, the clock, and 231 Gazebo ground-truth odometry samples. Ground-truth position did not change over those samples.

Desktop and mobile browser checks exercised the sensor stream. Disabling only the depth relay cleared the map depth layer and retained the camera and LiDAR. Restoring the relay restored the layer. A saved snapshot verified the final amber rendering and confirmed both clouds clear when the stream expires. All 42 console tests, five depth tests and the production build passed. This establishes the stationary simulator integration. Physical mount calibration and real sensor performance remain to be measured.

The [moving registration audit](moving-depth-registration.md) extends this evidence to one supervised warehouse route with an independent SLAM map and a fixed landmark check.
