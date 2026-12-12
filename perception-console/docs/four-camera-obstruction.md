# Four-camera obstruction in Gazebo

The stationary doorway rig uses four 480 × 288 RGB cameras and one 360° GPU LiDAR at 5 Hz. The four simulated mounts face forward, left, right and back. Each image requires a matching CameraInfo frame and acquisition stamp, valid pinhole intrinsics, and an optical transform from the map at that acquisition. The simulation uses zero distortion. The optical basis comes from the mount pose in the generated SDF. Preserve the raw ROS headers when adapting the rig to fitted hardware.

One tracker groups registered LiDAR returns against the planned route. It evaluates calibrated views for the same group and selects the one with the most visible supporting points. Two consecutive observations of the same track and event confirm the obstruction. The first camera, image digest, color and range stay attached to the incident through a view change. The marker follows the current image. Gazebo prop coordinates enter the verification comparison only.

## Measured result

The 24-second recording contains 121 snapshots. Each camera had 173 raw image, CameraInfo and LiDAR stamp matches including time outside the replay. The first two supporting acquisitions occurred at 15.8 and 16.0 seconds on the simulation clock. The left camera supplied 32 projected points, a turquoise color estimate and a measured surface range of 1.947 m. The class stayed unknown. Removing the left view or shifting all image stamps by 1 ms prevented confirmation. The other directions have synthetic projection controls. This single prop placement tests the left camera in Gazebo. [Combined evidence](evidence/four-camera-obstruction.json)

The normal browser and speech subscriber consumed the recorded sensor snapshots through the live world interface. The operator saw one alert at sequence 51 and again after reconnect at 53. The active frames were replayed at 750 ms intervals. Kitten Nano took 3.814 s on the WSL host to render the English line. ALSA received one silent submission at sequence 56 with evidence age 27.3 ms. The subscriber suppressed 30 repeats. The card cleared at 82. Whisper Small recovered the range and meaning and added “so” to the spoken text in transcription. The literal match flag is false.

## Repeat

Use the [Linux runtime, model and browser setup](jetson-fleet-prep.md) and a built console. Run from this checkout's perception-console directory in WSL. For an existing capture point `trial` to the directory containing `capture/` and skip the launcher. Use a new output directory for delivery. For a new capture use an idle private ROS domain, ROS 2 Jazzy and Gazebo Harmonic.

```bash
trial="$PWD/../../trial-2"
mkdir -p "$trial"
ROS_DOMAIN_ID=149 RBW_SURROUND_OBSTRUCTION=1 RBW_LIVE_OBSTRUCTION_FILE="$trial/world.json" \
  bash ros/run_doorway.sh "$trial/capture"
```

The test below uses the Windows Edge and Playwright installation from WSL, a Linux Node on PATH and the extracted Kitten directory in `kitten_model`. The SSH forward has ephemeral keys and loopback listeners only.

```bash
python3 -B benchmarks/check_jetson_fleet.py "$trial" "$trial/delivery" --new-capture \
  --kitten-model "$kitten_model" --bridge-port 4303 \
  --playwright /mnt/c/Users/deepk/.codex/tools/playwright-mcp/node_modules/playwright \
  --browser-node '/mnt/e/Program Files/NodeJs/node.exe'
```

Use the existing Windows Whisper environment and the same delivery folder. From PowerShell in perception-console run

```powershell
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
& $py -B benchmarks/transcribe_obstruction_wav.py ../../trial-2/delivery --checkpoint ../../../offline-speech-replay/small.pt --ffmpeg $ffmpeg
```

In WSL run the raw-bag check with the same trial. It writes source-verification.json and the selected first-camera-frame.jpg. Use a copy of the trial directory to retain an earlier verification.

```bash
source /opt/ros/jazzy/setup.bash
python3 -B ros/verify_surround_obstruction.py "$trial" "$trial/delivery"
python3 -B -m unittest discover -s benchmarks -p test_obstruction_tracks.py
```

The field test still requires measured camera calibration and clock alignment, a real sensor publisher, the Orin NX workload, speaker listening and a remote operator. The four RGB views use simulated optics. Hardware depth streams and physical coverage remain unmeasured.
