#!/usr/bin/env bash
set -e -o pipefail

out="$(realpath -m "${1:?Supply a fresh local capture directory}")"
if [[ -e "$out" ]]; then
  echo "Choose a fresh capture directory: $out" >&2
  exit 2
fi
mkdir -p "$out/ros-log"
here="$(cd "$(dirname "$0")" && pwd)"
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-131}" ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_LOG_DIR="$out/ros-log"
export GZ_PARTITION="rbw_doorway_${ROS_DOMAIN_ID}_$$" GZ_IP=127.0.0.1

start() {
  local log="$1"
  shift
  setsid "$@" >"$out/$log.log" 2>&1 &
  pid=$!
}
stop() {
  if [[ -n "$1" ]]; then
    kill -INT -- "-$1" 2>/dev/null || true
    for attempt in {1..40}; do
      if ! kill -0 -- "-$1" 2>/dev/null; then break; fi
      sleep 0.15
    done
    kill -TERM -- "-$1" 2>/dev/null || true
    wait "$1" 2>/dev/null || true
  fi
}
sim= bridge= bag=
cleanup() {
  stop "$bag"
  stop "$bridge"
  stop "$sim"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

world="$here/doorway.sdf"
capture_args=()
world_args=()
extra_bridge=()
extra_record=()
if [[ "${RBW_SURROUND_OBSTRUCTION:-0}" == 1 ]]; then
  : "${RBW_LIVE_OBSTRUCTION_FILE:?The surround fixture needs an isolated snapshot path}"
  world_args+=(--surround)
  capture_args+=(--surround)
  for camera in left right rear; do
    extra_bridge+=("/rbw/doorway/$camera@sensor_msgs/msg/Image[gz.msgs.Image"
                   "/rbw/doorway/$camera/info@sensor_msgs/msg/CameraInfo[gz.msgs.CameraInfo")
    extra_record+=("/rbw/doorway/$camera" "/rbw/doorway/$camera/info")
  done
fi
if [[ -n "$RBW_LIVE_OBSTRUCTION_FILE" ]]; then
  world="$out/unfamiliar-world.sdf"
  python3 -B "$here/obstruction_fixture.py" "$here/doorway.sdf" "$world" "${world_args[@]}"
  capture_args+=(--world "$world" --live-obstruction "$RBW_LIVE_OBSTRUCTION_FILE")
fi

start gazebo gz sim -s -r --headless-rendering "$world"
sim=$pid
for attempt in {1..20}; do
  if gz topic -l | grep -q '^/rbw/doorway/lidar/points$'; then break; fi
  sleep 0.25
done
start bridge ros2 run ros_gz_bridge parameter_bridge \
  '/world/rbw_doorway/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock' \
  '/rbw/doorway/front@sensor_msgs/msg/Image[gz.msgs.Image' \
  '/rbw/doorway/info@sensor_msgs/msg/CameraInfo[gz.msgs.CameraInfo' \
  '/rbw/doorway/lidar/points@sensor_msgs/msg/PointCloud2[gz.msgs.PointCloudPacked' \
  "${extra_bridge[@]}" \
  '/world/rbw_doorway/set_pose@ros_gz_interfaces/srv/SetEntityPose' \
  --ros-args -r /world/rbw_doorway/clock:=/clock
bridge=$pid
start bag ros2 bag record -s mcap -o "$out/raw" --topics /clock /tf /tf_static \
  /rbw/doorway/map /rbw/doorway/route /rbw/doorway/front /rbw/doorway/info /rbw/doorway/lidar/points "${extra_record[@]}"
bag=$pid
timeout --signal=INT 155 python3 -B "$here/capture_doorway.py" "$out" "${capture_args[@]}" --ros-args -p use_sim_time:=true
stop "$bag"
bag=
ros2 bag info "$out/raw" >"$out/bag-info.txt"
