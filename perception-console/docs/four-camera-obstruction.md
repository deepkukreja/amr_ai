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
## Live 5 Hz trial and source-rate repeat

[Measured results](evidence/normal-rate-speech.json) for stationary trial normal-1. All four images and calibration streams intersected the LiDAR scan on 120 successive ticks from 5.4 to 29.2 seconds of simulation time. The left camera confirmed the object with LiDAR at 15.4 and 15.6 seconds. Speech and the authenticated localhost Fleet browser received the same incident at sequence 51. The browser showed one alert across reconnect and cleared it at recovery. Speech suppressed 30 repeats. No motion requests or microphone inputs occurred.

Host monotonic timing starts when the subscriber accepts the first incident and ends just before launching aplay -D null. It excludes upstream detection, transport, startup and physical audio latency.

| Trial | Preparation ms | Incident to submission ms | Result |
| --- | ---: | ---: | --- |
| Concurrent Gazebo | 7220.2 | 186.4 | Fresh sequence 52 |
| Source-rate replay, on demand | 0 | 4858.5 | One submission |
| Source-rate replay, prepared | 6495.6 | 199.7 | Fresh sequence 52 |
| Another on-demand replay | 0 | — | Render took 6713.4 ms. Clear at 82 suppressed submission. |

The last row comes from the individual voice and Fleet receipts. The initial positive-only harness rejected that outcome. Use --expect-cleared to assert suppression when deliberately testing that case. Host timing varies. Whisper Small inserted “so” in the live WAV transcription. Literal matching failed. Synthesized file digests apply to individual runs.

One exact English phrase is rendered before subscribing and held in memory for that Kitten instance and voice. A different phrase, model instance or voice misses. The prior receipt supplies text only. Every alert needs a newer paired observation for the same session and unchanged incident, with evidence age at most one second. The Linux guard checks again during ongoing playback about every 50 ms and terminates its own player on loss of evidence. This last guard was added after the live run and tested with a simulated long-running player. Silent ALSA cannot establish audible cutoff, intelligibility or Jetson performance.

### Repeat on the integration host

Use the setup above from perception-console in WSL with a built console and the local capture. Pick fresh output directories and an unused loopback port. The first command replays at acquisition intervals. The second measures on-demand synthesis.

```bash
tools="$PWD/../../../jetson-fleet-prep/tools"
export PYTHONPATH="$tools/linux-deps" PATH="$tools/alsa/usr/bin:$PATH"
trial=../../normal-1
prior=../../trial-1/delivery/fleet-receipt.json
common=(--new-capture --bridge-port 4311
  --kitten-model /tmp/rbw-surround-kitten.2KpTqx/kitten-nano-en-v0_1-fp16
  --node /tmp/rbw-jetson-prep-node/node-v26.9.0-linux-x64/bin/node
  --playwright /mnt/c/Users/deepk/.codex/tools/playwright-mcp/node_modules/playwright
  --browser-node '/mnt/e/Program Files/NodeJs/node.exe')
python3 -B benchmarks/check_jetson_fleet.py "$trial" "$trial/repeat-hot" "${common[@]}" --source-rate --prepare-from "$prior"
python3 -B benchmarks/check_jetson_fleet.py "$trial" "$trial/repeat-cold" "${common[@]}" --source-rate
python3 -B -m unittest discover -s tests -p test_live_obstruction_voice.py
source /opt/ros/jazzy/setup.bash
python3 -B ros/verify_surround_obstruction.py "$trial" "$trial/live"
```

For a new concurrent trial reserve a free domain and use a fresh trial root. Replace the first replay command with the following, then use the Windows file transcription and raw verifier above with the new trial and live folder. The bridge stays on localhost and the SSH credentials exist only for the test.

```bash
trial=../../normal-2
python3 -B benchmarks/check_jetson_fleet.py "$trial" "$trial/live" "${common[@]}" --live-domain 149 --prepare-from "$prior"
```
