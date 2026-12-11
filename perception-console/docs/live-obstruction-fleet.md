# Synchronized unfamiliar obstruction on the live Fleet stream

The isolated Gazebo Harmonic and ROS 2 Jazzy fixture replaces the doorway actor's visuals with one unfamiliar turquoise prop. The 5 Hz front RGB camera and GPU LiDAR produce real simulation sensor messages. The calibrated rig captures them at the same ROS simulation acquisition. The class-free tracker finds a persistent group that intersects the scripted route and projects its points onto the matching camera image. An incident requires two consecutive accepted pairs with the same obstruction event and track. The color hint uses only the pixels supported by projected range points. The fixture geometry and ground truth are reserved for verification, and the object class stays unknown.

The atomic ROS snapshot feeds the normal `/api/v1/world?scenario=ros-world` Fleet stream. The bridge withholds the incident when the paired evidence is missing, stale, mismatched or geometrically invalid. The immutable first observation keeps the incident identity, range and wording stable while the current active camera image and marker update. The live operator view displays one alert with that incident and the marked camera region. A separate speech subscriber reads the same GET stream and speaks a newly observed incident once. It suppresses incidents already active at startup and repeats while a speech worker plays the announcement. Neither consumer issues navigation or velocity commands. The scenario's scripted pose service drives the simulated rig and prop.

## Measured output

Run `7d465484fd7941da869cf14ea52d089c` recorded 120 LiDAR-anchored snapshots. The raw MCAP's first alert used a camera image and LiDAR message with exactly the same header stamp, `18000000000` ns simulation time. Replay from the bag matched the camera bytes, LiDAR point cloud transformed with recorded TF, and the calibration. The first observation used 42 projected support points and measured a range of 1.779 m. The measured surface was 0.259 m from the independent prop center, compared with an 8 ms difference in ground-truth sampling time.

> I see a turquoise object about 1.8 meters away in my path. I can't identify it. I need operator assistance.

The Edge operator view and Windows voice subscriber received the same entire incident at stream sequence 62. The browser reconnected on sequence 67 and showed that same incident once. The card cleared when the active sensor evidence ended. The voice subscriber suppressed 20 repeat frames. Windows native playback completed one call and independent file loopback recovered all the intended words from the exact submitted WAV. This is a fresh simulation sensor run feeding a live loopback Fleet client and a Windows bench speaker. Room listening, physical robot and Jetson operation, general object naming, and a remote Fleet deployment are separate checks.

## Repeat

Use an isolated checkout, Python 3.11 with the existing Windows SAPI/FFmpeg bench and Playwright with Microsoft Edge. On Windows, choose a new trial directory and start the normal console before the producer:

```powershell
$amr = 'C:/Users/deepk/OneDrive/Documents/ChatGPT/amr'
$trial = "$amr/work/live-obstruction/trial-2"
New-Item -ItemType Directory -Path $trial | Out-Null
$env:RBW_ROS_WORLD_FILE = "$trial/world.json"
$env:RBW_PORT = '4293'
npm run build
node server/index.mjs
```

From this checkout's `perception-console/`, start the following subscribers in separate terminals with the same `$trial` variable. Start the producer when the browser reports that it has subscribed. The voice runner records a WAV by default. With a willing listener, append `--windows-native-playback` for one bench speaker call.

```powershell
$env:RBW_PLAYWRIGHT_MODULE = 'C:/Users/deepk/.codex/tools/playwright-mcp/node_modules/playwright'
node benchmarks/check-live-obstruction.mjs 4293 "$trial/fleet-receipt.json"
```

```powershell
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
& $py -B benchmarks/play_live_obstruction.py "$trial/voice" --port 4293 --ffmpeg $ffmpeg --seconds 120
```

In WSL, use a private ROS domain with no other processes. The launcher owns its Gazebo partition, bridge and bag recorder and stops them on exit. Retain the MCAP locally.

```bash
base='/mnt/c/Users/deepk/OneDrive/Documents/ChatGPT/amr/work/live-obstruction'
source_dir="$base/source/perception-console"
trial="$base/trial-2"
stage=$(mktemp -d /tmp/rbw-live-obstruction-XXXXXX)
cp -r "$source_dir/ros" "$stage/ros"
mkdir "$stage/benchmarks"
cp "$source_dir/benchmarks/obstruction_tracks.py" "$stage/benchmarks/"
sed -i 's/\r$//' "$stage/ros/run_doorway.sh"
export ROS_DOMAIN_ID=147 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export RBW_LIVE_OBSTRUCTION_FILE="$trial/world.json"
bash "$stage/ros/run_doorway.sh" "$trial/capture"
source /opt/ros/jazzy/setup.bash
python3 -B "$source_dir/ros/verify_live_obstruction.py" "$trial"
```

The verifier compares the full event from both consumers, re-registers the original LiDAR points from the raw bag and reprocesses the exact camera image. It writes `source-verification.json` and the original `first-camera-frame.jpg`. The session and sensor time differ across fresh runs. Image, world and WAV hashes in the receipt identify the exact artifacts of each run.
